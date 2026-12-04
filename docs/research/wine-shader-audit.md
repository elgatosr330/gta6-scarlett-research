# Full audit: every runtime-compiled shader, Wine vs Microsoft

**2026-12-04.** Follow-up to
[wine-d3dcompiler-black-world.md](wine-d3dcompiler-black-world.md), which found
three shaders failing to compile under Wine's bundled `d3dcompiler_47.dll` — by
accident. This audit answers the obvious next question: **how many more?**

**Answer: 21 of 56, and eleven of those are on the default play path.** The
three already known were the tip of it. Every one of the 21 compiles cleanly
against Microsoft's `d3dcompiler_47.dll`, so all of them are fixed by the same
one-line launcher change — but they are listed here because each was an
independently broken subsystem, and because this maps the compiler's real gaps
for anyone who cannot use the native DLL.

## Method

Every `D3DCompile` call site in `leonida-gpu` was enumerated (12 direct, plus 15
more reached through the shared `host::compile` wrapper). Each shader was
extracted **composed exactly as the runtime composes it** — including the
generated `#define` preludes, with runtime-dependent values taken from the real
launcher, not guessed — then compiled as its real target/entry pair against both
compilers. 56 (shader, target, entry) combinations in total.

Harness: `d3dc_audit.c` (manifest-driven; reads `files.txt`, one
`path|target|entry` per line). Wine's builtin was exercised in a throwaway
prefix so the real prefix's native DLL could not shadow it. Compiler identity is
confirmed by error-code namespace: `E5xxx`/`W5xxx` = vkd3d/Wine,
`X3xxx` = Microsoft.

## Results

**Fail under Wine, compile under Microsoft — 21.** Sorted by exposure.

| Play path | Shader | Entry | Wine error |
|---|---|---|---|
| **yes** | `ambient-keep` | `keep`, `mean` | `GetDimensions` not defined on `RWTexture2D<float3>` |
| **yes** | `ambient-air` | `clear_air` | `GetDimensions` not defined on **`RWTexture3D<float3>`** |
| **yes** | `ambient-place` | `place` | Structured buffers store is not implemented |
| **yes** | `ambient-gather` | `gather` | Structured buffers store is not implemented (×3) |
| **yes** | `card-compare` | `main` | **`Load4`** not defined on `RWByteAddressBuffer` |
| **yes** | `places-plain` | `main` | Structured buffers store is not implemented |
| **yes** | `places-comparing` | `main` | Structured buffers store is not implemented |
| **yes** | `wide-probe` | `main` | `InterlockedAdd` not defined on `RWByteAddressBuffer` |
| **yes** | `clamp-single` | `main` | `InterlockedOr` not defined on `RWByteAddressBuffer` |
| **yes** | `clamp-batch` | `main` | `Load` not defined on `RWByteAddressBuffer` |
| cond. | `stretch` | `stretch` | `GetDimensions` not defined on `RWTexture2D<float4>` |
| cond. | `clamp-single-wide`, `clamp-batch-wide` | `main` | as their base variants |
| cond. | `inplace-sum` | `main` | `Load` not defined on `RWByteAddressBuffer` |
| no | `upcheck` | `main` | `InterlockedAdd` not defined on `RWByteAddressBuffer` |
| no | `merge`, `bench-old-clamp`, `replay-test-add`, `replay-test-clamp` | `main` | `Load` / `Interlocked*` on `RWByteAddressBuffer` |
| no | `replay-test-draw` | `vs` | Unbounded resource arrays |

**Fail under both:** 1 — `replay-test-draw` `[ps]`, unbounded resource arrays;
test-only, and it needs `D3DCOMPILE_ENABLE_UNBOUNDED_DESCRIPTOR_TABLES` which
only that site passes. Not a Wine gap.

**Clean under both:** 34, including `compose-vs`/`compose-ps` — the two-plane
composer that draws the HUD, map, menus and subtitles. That one was a live
worry (it depends on `[RootSignature(...)]` surviving into the blob, which it
recovers with `CreateRootSignature`) and it is fine.

## What each play-path failure actually cost

- **The whole indirect-light stand-in** (`ambient-*`, 5 entries). `ambient::make()`
  compiles seven shaders with `?`; `keep` fails first, so the other six were
  never even handed to the compiler. One `WARN` — *"no stand-in for the indirect
  light"* — and `ambient::after()` then returns false for every role, every
  frame: no indirect light indoors, stale probe blocks left in place, no cap on
  atmospheric scatter, no reflection guard. **Note the masking:** fixing only
  `GetDimensions` would not have restored it — `place` and `gather` fail
  independently on structured-buffer stores behind it.
- **The card-resident copy subsystem** (`card-compare`). The quietest of the
  set: its call site passes `None` for the error blob, so **no `E5005` text
  exists anywhere in the log** — the only trace is one detail-free `WARN`. This
  is the subsystem the launcher spends eight env vars tuning.
- **The pipeline library on NVIDIA** (`places-plain`, `places-comparing`).
  NVIDIA-gated, and this box is an RTX 5060 Ti, so it was live. Failure silently
  disables the library for every static-sampler pipeline — i.e. driver
  recompilation every run, the background compile storm already documented as a
  measured cost.
- **A false hardware verdict** (`wide-probe`) — the subtlest. On failure
  `ask_wide` returns `Err`, `runs_wide` caches `false`, and the log records at
  INFO that *the card does not run wide dispatches*. That is a lie about the
  **hardware**, caused by the compiler. `widest()` then returns 65,535, which is
  baked into both clamps as `WIDEST`, cutting indirect dispatches above that.
  leonida's own source notes what that costs: on an RTX 4060 Ti the lower-left
  sixth of the picture gets no final gather in any frame. Nobody would have
  suspected a compiler here — it reads as a hardware fact.
- **The upscaler** (`stretch`, conditional — fires when the DLSS path declines).
  On failure the output texture is never written and the frame keeps whatever
  was in it. This is the best structural candidate yet found for the
  **"silent exit from world rendering"** failure mode, where rendering stops but
  the process lives. Note its call site retries the compile *every dispatch*
  while a `Once` suppresses every warning after the first.
- **A false feature verdict** (`inplace-sum`, behind `LEONIDA_INPLACE_PROBE`).
  The probe swallows the compile error into "the driver cannot do GPU writes
  through a host-opened heap" — ruling out the port-1 in-place path for a reason
  that is not true. Anyone who ran that probe under Wine before the native-DLL
  swap should re-run it.
- **A diagnostic that lies** (`upcheck`). Fails by reporting *zero* mismatches,
  so `LEONIDA_UPCOPY_CHECK=1` under Wine returns a clean result that means
  nothing.

## The compiler's gap list, consolidated

Measured, not inferred. `RWByteAddressBuffer`: `.Load`, `.Load4`,
`InterlockedAdd/Or/Max/CompareExchange` — **all missing**; `.Store` works.
`RWTexture2D<T>`/`RWTexture3D<T>`: `GetDimensions` missing; element access and
element atomics work. `RWStructuredBuffer`: plain **store** missing, element
atomics (`InterlockedAdd(buf[0], …)`) work, interlocked on a struct *field*
missing. Groupshared: scalar atomics and indexed **loads** work, indexed
**stores** and indexed atomics missing. Also missing: unbounded resource arrays.
`ByteAddressBuffer` (read-only) `.Load` works.

## Why this generalises

Three structural lessons, each of which cost real rendering here:

1. **A failed compile is non-fatal in this runtime.** Every one of these
   degrades silently. That is a design choice that makes a compiler gap
   invisible.
2. **One failure masks others.** Where several shaders are built with `?` in one
   function, only the first ever reaches a log. Four of the findings above have
   never appeared in any log and could not have been found by reading one.
3. **A failure can masquerade as a hardware or driver fact.** `wide-probe` and
   `inplace-sum` both convert a compiler gap into a confident, wrong statement
   about the machine — the kind of thing that gets written down as a constraint
   and designed around.

Any Linux/Proton user of a VIctory-family runtime that compiles helper shaders
at runtime is exposed to all of this.

## Reproducing

```sh
cd ~/Documents/.harness-tmp
# files.txt holds one  audit/<name>.hlsl|<target>|<entry>  per line
WINEDLLOVERRIDES="d3dcompiler_47=n" wine d3dc_audit.exe      # Microsoft (prefix DLL)
WINEPREFIX=$PWD/auditpfx wine wineboot -u && \
  WINEPREFIX=$PWD/auditpfx wine d3dc_audit.exe               # Wine builtin
```

The extracted `.hlsl` files and the harness stay local (they are derived from
leonida's GPL source, not from game content, but there is no reason to carry
them here); this document is the result.
