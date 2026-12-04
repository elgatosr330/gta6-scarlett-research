# The black world on Linux: Wine's incomplete HLSL compiler

**Root cause found and fixed 2026-12-04.** On Linux/Wine, leonida renders a mostly
black world not because of anything in its renderer, but because **Wine's bundled
`d3dcompiler_47.dll` cannot compile leonida's own runtime helper shaders**, and a
failed compile is non-fatal — it just silently drops the work those shaders gate.

Everything below is reproduced on this machine (RTX 5060 Ti, Flatpak
`org.winehq.Wine` 11.0, kernel 7.1, leonida base `f37c4a87d`). Sources are the
runtime's own log and a compiler probe harness; no game content is involved.

---

## 1. Symptom

Game boots, audio and subtitles play, HUD draws, ~3–6 fps — but the 3D world is
black or nearly so. Per-frame counters showed only ~208–321 of ~1,100+ issued
draw/indirect executions ever landing on the GPU (see
[perf-optimization-plan.md](perf-optimization-plan.md) "Layer 5 — rendering
coverage"). The largest missing bucket was indirect executions refused as
"not bounded", 895–4,068 per frame.

That bucket had been attributed to argument-buffer **stride/alignment**
validation (`indirect.rs::validate_layout`). That was wrong.

## 2. Root cause [verified]

leonida compiles a few small HLSL helper shaders **at runtime** with
`D3DCompile` (`indirect.rs::make_from`). Under Wine/Proton that call lands in
Wine's `d3dcompiler_47.dll`, which is a **vkd3d-derived reimplementation of
Microsoft's 2017 open-sourced HLSL compiler and is materially incomplete**.

From an actual run's log (`game_run_tuned.log`, 2026-12-04T03:34:59Z):

```
WARN leonida_gpu::indirect: argument clamp: clamp:39:22:
     E5005: Method 'Load' is not defined on type 'RWByteAddressBuffer'.
WARN leonida_gpu::indirect: no batched argument clamp: records are clamped one at a time
WARN leonida_gpu::indirect: argument clamp: clamp:140:10:
     E5005: Method 'InterlockedOr' is not defined on type 'RWByteAddressBuffer'.
WARN leonida_gpu::indirect: no argument clamp: indirect execution dropped
WARN leonida_gpu::host: a shader of ours: leonida:38:12:
     E5005: Method 'GetDimensions' is not defined on type 'RWTexture2D<float3>'.
WARN leonida_gpu::ambient: no stand-in for the indirect light
```

The chain is direct: **the argument clamp fails to compile → there is no clamp →
every indirect execution is dropped → most of the world is never drawn.** The
"not bounded" message (`draw.rs:6791`) reads *"no clamp, or arguments not
4-byte aligned"* — it was the **first** clause all along, not the second.

A third shader (the indirect-light stand-in) dies the same way, which is part of
why lighting looked wrong.

## 3. What Wine's compiler does and does not accept [verified]

Measured directly by compiling probe shaders as `cs_5_1` through each DLL
(harness: a small PE that `LoadLibrary`s `d3dcompiler_47.dll` and calls
`D3DCompile`). `E5005` = "not defined", `E5017` = "not yet implemented".

| Construct | Wine 11.0 builtin | Microsoft native |
|---|---|---|
| `ByteAddressBuffer.Load` (read-only) | OK | OK |
| `RWByteAddressBuffer.Load` | **E5005** | OK |
| `RWByteAddressBuffer.InterlockedOr/Add/CompareExchange` | **E5005** | OK |
| `RWStructuredBuffer<uint>` plain store `buf[i] = x` | **E5017** "Structured buffers store is not implemented" | OK |
| `RWStructuredBuffer<uint>` **element** atomics, `InterlockedAdd(buf[0], v, old)` | **OK** | OK |
| …but on a **struct field**, `InterlockedAdd(buf[0].v, …)` | **E5017** "Non-direct structured resource interlocked targets" | OK |
| `RWTexture2D<uint>` element atomics (lvalue) | OK | OK |
| `RWTexture2D<float3>.GetDimensions` | **E5005** | OK |
| groupshared **scalar** atomics | OK | OK |
| groupshared **array**, indexed **load** | OK | OK |
| groupshared **array**, indexed **store** | **E5017** "Store to indexed TGSM" | OK |
| groupshared **array**, indexed atomics | **E5017** | OK |
| leonida's two clamp shaders, **unmodified** | **FAIL** | **OK** |

Note the error-code namespaces differ (`E5005`/`E5017` from vkd3d vs `X3004`/
`X3084` from Microsoft) — a quick way to confirm which compiler is live.

**All Wine and Proton builds share the same implementation.** Wine 11.0,
Proton Experimental and Proton 9.0 Beta all ship a byte-identical 370,547-byte
`d3dcompiler_47.dll` and all fail identically. Swapping *between* them cannot
help; only Microsoft's own DLL (~4 MB) is complete.

## 4. The fix [verified end-to-end]

Put Microsoft's `d3dcompiler_47.dll` in leonida's Wine prefix and override to
native. **No leonida source change, no rebuild.**

```sh
PFX=~/.local/share/leonida/prefix/drive_c/windows/system32
cp -a "$PFX/d3dcompiler_47.dll" "$PFX/d3dcompiler_47.dll.wine-builtin-bak"   # keep the builtin
install -m 0644 /path/to/microsoft/d3dcompiler_47.dll "$PFX/d3dcompiler_47.dll"
export WINEDLLOVERRIDES="dxgi=n;d3dcompiler_47=n"
```

`tools/launch_tuned.sh` now sets that override and warns at launch if the
prefix's DLL is under 1 MB (i.e. still Wine's builtin).

**Where to get it:** it is a standard Microsoft redistributable, already present
in most Wine prefixes that have run a D3D game, and installable with
`winetricks d3dcompiler_47`. **It is deliberately not committed to this
repository** — see [CONTRIBUTING.md](../../CONTRIBUTING.md); document the
method, never ship the binary. Wine's builtin is ~217–370 KB, Microsoft's ~4 MB.

**Validation performed** (2026-12-04): the **unmodified** clamp shaders from
`f37c4a87d` were extracted, composed exactly as `make_from` composes them
(`#define WIDEST 65535u`, `#define REST 0`), and compiled through the *same*
flatpak wine wrapper and the *same* prefix the game launches with, with the
harness-local DLL removed so the compiler had to resolve from the prefix. Both
compiled clean. The deployed `leonida.exe` already contains these original
shaders, so the fix needs no rebuild.

### Result (measured in-game, 2026-12-04)

Launched with the override, no rebuild, same `game_scarlett_patched.exe` and the
same already-deployed Port #8 `leonida.exe`:

| | Before (Wine builtin) | After (Microsoft native) |
|---|---|---|
| `argument clamp: … E5005` in log | every run | **0 occurrences** |
| Indirect executions dropped | 895–4,068 / frame | **0** (one signature-specific INFO, unrelated) |
| Draws landing | 208–321 / frame | **3,369 / frame** |
| Remaining drops | "not bounded" (no clamp) | only `skipped shader <hash>` — the intentional RT skip-list |
| Indirect-light stand-in | "no stand-in for the indirect light" | compiles; draws |
| World | black | **visible** (owner-confirmed: "I can see the world perfectly") |

The intro cutscene renders but with artefacts — a separate issue, tracked apart
from this one.

## 5. The source-rewrite alternative, and why it was not taken

A parallel attempt rewrote both clamp shaders to dodge the Wine limitations:
groupshared arrays replaced with scalar bitfields, and the atomic budget moved
from a `RWByteAddressBuffer` to an R32_UINT texture behind a new
`BUDGET_IS_TEXTURE` / `LEONIDA_INDIRECT_CARD_BUDGET` path. It does compile under
Wine (verified). It was **not** deployed, for three reasons:

1. **Unnecessary** — Microsoft's compiler takes the original shaders as-is.
2. **Narrower** — it fixes only the two clamps. The indirect-light stand-in
   (`GetDimensions` on `RWTexture2D<float3>`) and any future runtime-compiled
   shader would still fail. The DLL fix covers all of them at once.
3. **Not correct yet** — review of the uncommitted change found the texture path
   is incompletely plumbed, and it is **on by default**
   (`card_budget()` is true unless `LEONIDA_INDIRECT_CARD_BUDGET=0`):
   - `make_card_budget()` builds a `D3D12_RESOURCE_DIMENSION_TEXTURE2D` whose
     `Format` is never set, so it defaults to `DXGI_FORMAT_UNKNOWN` — not valid
     for a Texture2D.
   - The shader declares `RWTexture2D<uint> budget : register(u1)`, but the root
     signature still declares `UAV(u1)` as a **root descriptor** and the code
     binds it with `SetComputeRootUnorderedAccessView(4, budget)`
     (`indirect.rs:991`, `batch.rs:497`). In D3D12 a root descriptor can only
     address a buffer, never a texture; a texture UAV needs a descriptor table.
     (`GetGPUVirtualAddress()` also returns 0 for a texture.)

   The second defect is not a plumbing oversight but a design dead end: a
   texture UAV **cannot** be reached through a root descriptor at all, so it
   would need a descriptor table, which would need `SetDescriptorHeaps` on the
   title's own command list — something the clamp deliberately avoids by
   running heap-agnostically on root descriptors alone. Microsoft's own
   documentation for `SetComputeRootUnorderedAccessView` is explicit about the
   `BufferLocation` parameter: *"The GPU virtual address of the buffer.
   Textures are not supported."* Root SRV/UAV descriptors are spec-limited to
   raw or structured buffers.

**The correct source-side fix, if one is ever wanted** (e.g. for users who
cannot install Microsoft's DLL) is therefore **not** a texture but
`RWStructuredBuffer<uint>`, which *is* legal in a root descriptor and which
Wine's compiler does accept for element atomics. Verified on this machine
2026-12-04: both clamps, with only the budget declaration swapped to
`RWStructuredBuffer<uint> budget : register(u1)` and the macros changed from
`budget[uint2(word, 0)]` to `budget[word]`, compile **OK under Wine's builtin**
(checked in a clean throwaway prefix) **and under Microsoft's** — so the
`BUDGET_IS_TEXTURE` branch, the `card_budget()` coupling and the entire
`host.rs` texture apparatus can all be deleted rather than fixed. That change
needs no descriptor heap and keeps the root descriptor legal.

> **Correction, recorded for honesty:** an earlier probe here concluded
> structured-buffer atomics were unsupported by Wine. That probe was malformed
> HLSL — it used `InterlockedAdd(buf, 0, 1u, old)`, which is the
> `RWByteAddressBuffer` *method* signature, not the structured form. The
> correct `InterlockedAdd(buf[0], 1u, old)` works. The false negative was
> caught by an independent review pass and then re-verified directly.

**If that work is ever resumed**, use the structured-buffer form above, not the
texture. For now the recommendation is to keep the unrelated parts of that
working tree (the Port #8 `LEONIDA_PUBLISH_ASKED` work in `watch.rs`, the
instrumentation in `host.rs`) and drop the clamp-shader and `card_budget`
hunks — with the native DLL in place they buy nothing.

## 5b. It was not three shaders — it was twenty-one

A full audit of every runtime-compiled shader (56 target/entry combinations)
found **21 that fail under Wine and compile under Microsoft**, eleven of them on
the default play path: the entire indirect-light stand-in, the card-resident
copy subsystem, the NVIDIA pipeline library, the upscaler, and a wide-dispatch
probe whose failure is logged as a false statement about the *hardware*. Four of
them had never appeared in any log, because one failed compile masks the rest.
Full table and consequences: [wine-shader-audit.md](wine-shader-audit.md).

## 6. Why this matters beyond this machine

Every Linux/Proton user of a VIctory-family runtime that compiles helper shaders
at runtime is exposed to this, and the failure is **silent by design** — a
`WARN` buried in a log, with the only visible symptom being missing geometry.
Published Linux frame-rate numbers for these ports may have been measured on
runs that were never drawing the full scene. Worth checking before treating any
Linux-vs-Windows performance comparison as like-for-like.

## 7. Open item

This fix restores the clamp, so indirect executions should stop being dropped.
What that does to the **frame rate** is a separate question and is still
unmeasured: drawing the world that was previously skipped costs GPU time the
black-world runs never paid. The Layer 4/5 A/B queue in
[perf-optimization-plan.md](perf-optimization-plan.md) should be re-baselined
after this change — earlier A/B numbers were taken while most of the scene was
being dropped, so they do not describe a real workload.
