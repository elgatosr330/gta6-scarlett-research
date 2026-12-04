# GTA VI (Scarlett) — XMem / Unified-Memory Architecture (consolidated overview)

**Scope.** A single-page synthesis of how `game_scarlett_master.exe` builds and uses its
unified-memory (XMem / UMA) arenas, tying the granular decompilation docs together and stating the
remaining optimization lever for a discrete system-RAM + VRAM PC.

**Read this with:** [`uma-memory-manager.md`](../../../gta6-scarlett-research/docs/decompilation/uma-memory-manager.md)
(the 9 XMem functions in detail) and
[`xmem-flag-analysis.md`](../../../gta6-scarlett-research/docs/decompilation/xmem-flag-analysis.md)
(all 74 call sites, flag/tag bit decode, patch status). Both live in the public
research repo; only this `notes/` + `work/` tree holds verbatim decompilation.

> ## ⚠ Re-baseline required (2026-12-04) — read before acting on §1 or §5
>
> The cost measurements this document reasons from (the "~2 GB/frame" shadow
> compare, and the conclusion that **"the optimization target is the memory
> model, not the renderer"**) were all taken while the renderer was silently
> dropping roughly 90% of the scene. Wine's bundled `d3dcompiler_47.dll` could
> not compile leonida's runtime argument-clamp shader, so every indirect
> execution was refused: only 208–321 of ~1,100+ draws per frame ever reached
> the GPU. Fixed 2026-12-04 by using Microsoft's native d3dcompiler; draws
> landing went to **3,369/frame** and the world became visible. See
> [`wine-d3dcompiler-black-world.md`](../../../gta6-scarlett-research/docs/research/wine-d3dcompiler-black-world.md).
>
> Those numbers therefore describe a frame in which the GPU was nearly idle and
> CPU-side write tracking had little to compete with. **The claim that write
> tracking dominates is unproven for a frame that actually draws the world** and
> must be re-measured before the §5 lever is prioritized on its strength. The
> §2–§4 and §8 *structural* findings (arena construction, flag/tag decode, call
> sites) are unaffected — they are static reads of the binary.
This doc does **not** re-derive their tables; it adds the end-to-end construction narrative and the
classification strategy.

**Method.** Ghidra 12.1.4 headless decompilation of `game_scarlett_master.exe` (120,181,760 bytes),
project `scarlett_fs`, image base `0x140000000`. Verbatim import call-site disassembly in the local
(non-pushed) `work/exports/xmem_callsite_map.md`.

**DMCA note.** Analysis only: addresses, API signatures with immediate constants, prose control-flow.
No decompiled source, no assets, no binary.

**Confidence legend.** `[obs]` read from disassembly/decompilation · `[inf]` inferred · `[open]` needs more data.

---

## 1. The model in one paragraph

The game does not allocate GPU memory the way a normal D3D12 PC title does. It reserves large **virtual
ranges**, carves them into sub-regions, backs each region with **physical pages from one pool**
(`XMemAllocatePhysicalPages`), and maps those pages back in (`XMemMapPhysicalPages`). CPU and GPU are both
assumed to reach the *same* physical pages through that mapping — the unified-memory contract. On a PC,
leonida emulates every `XMem*` physical-page call and must keep a shadow/write-tracking view coherent
across two physically separate memories (system RAM + VRAM). **That tracking/copying is the dominant cost;
the optimization target is the memory model, not the renderer and not a frame-rate knob.**

---

## 2. How one arena is built end-to-end `[obs]`

Function `FUN_141e86440` (@ `0x141e86440`) builds a five-region arena from five size arguments. The
sequence, read directly from the decompilation (this is the narrative the per-function table in
`uma-memory-manager.md` implies but does not lay out as one flow):

1. **Reserve** one contiguous range: `XMemVirtualAlloc(addr=0, size=Σ5, flags=0x42000, tag=7)`.
2. **Carve** it into sub-regions with four `VirtualFree(ptr, size, MEM_RELEASE=0x8002)` at the boundaries.
3. **Re-allocate** each sub-region with the "real" flags and a per-region subtag:
   regions get `flags=0x20406000`, `tag=0x27`, subtags `0x1004 / 0x1404 / 0x8404 / 0x2404 / 0x2004`.
4. **Allocate physical backing for the whole arena at once**: page count = Σ(`size >> 16`) — i.e. one
   entry per **64 KB physical page** — then `XMemAllocatePhysicalPages(0x280, &totalPages, table)`.
5. **Map each sub-region's pages back in** with five `XMemMapPhysicalPages(regionBase, regionPages, table+off)`.
6. **Finalize**: a vtable call through an object at offset `0x428`, then init `FUN_140320090(&obj, (bytes>>2)&0x3fffffff, 4, 1)`.

Steps 4–5 are the unified-memory contract: one physical pool is allocated for the entire arena and mapped
into each virtual sub-region, so any CPU store is assumed immediately GPU-visible. On discrete hardware that
is false, which is exactly what forces leonida to interpose copies. The matching **teardown** is
`FUN_142473090` (unmap ×5 → `XMemFreePhysicalPages` → release VA).

> Granularity note: the page *count* uses 64 KB physical pages (`size >> 16`). Separately, most allocations
> set the **PAGES_2M** flag (bit `0x2000`) requesting 2 MB-aligned GPU mappings — see
> [`xmem-flag-analysis.md`](./xmem-flag-analysis.md). These are different things and both matter.

---

## 3. `XMemVirtualAlloc` argument mapping `[obs]`

Standard Windows register order with a fifth stack argument (confirmed against verbatim call-site asm, e.g.
the `arena_a` site `FUN_14193de10`: `XOR ECX,ECX; MOV RDX,R8; MOV R8D,0x20003000; MOV R9D,0x283;
MOV [RSP+0x20],0x2004`):

```
RCX = addr        (0 => allocator chooses)
RDX = size
R8D = flags       (packed 0x2xxxxxxx — bit-decoded in xmem-flag-analysis.md)
R9D = tag         (e.g. 0x27, 0x23, 0x283)
[RSP+0x20] = subtag (per-region id: 0x1004/0x1404/0x8404/0x2404/0x2004, …)
```

The full flag-bit and tag tables live in [`xmem-flag-analysis.md`](./xmem-flag-analysis.md); the load-bearing
bits are **PAGES_2M (`0x2000`)**, **GPU-coherent (`0x400000`)**, and **EXT (`0x4000`, only in `FUN_141e86440`)**.

---

## 4. The two single-site entry points — current status `[obs]`

| Import | Caller (call @) | What it does | Status under leonida |
|--------|-----------------|--------------|----------------------|
| `D3D12ConfigureVirtualMemoryX` | `FUN_141e1cf60` (@ `0x141e1cfe0`) | Declares the VM model to the D3D12-Xbox device (writes a struct field `[RDI+0x4]` just before the call) | **Already neutralized** — leonida's `configure_virtual_memory` returns `user_space()`; game-side call is a no-op (patch 003, check-only). All real translation is in leonida `host.rs`/`resource.rs`. |
| `XMemTransferMemory` | `FUN_142215fd0` (@ `0x14221608e`) | One-shot **16 MB** staging DMA (`mode=1`, size rounded to 2 MB, capped 16 MB) + working-set checks on heap `0x2000000a` | **Already NOP'd** (patch 002, verified safe) — leonida routes all transfers through its own copy queue. |

> Correction: an earlier draft of [`xmem-flag-analysis.md`](./xmem-flag-analysis.md) listed the
> `XMemTransferMemory` caller as `FUN_142216390`; the verbatim call-site map shows it is **`FUN_142215fd0`**
> (the call instruction is at `0x14221608e`). `uma-memory-manager.md` already has this right.

Because both single-site levers are already handled, the remaining game-side binary work is narrow; the big
remaining cost is on the **leonida emulation side** (see §5).

---

## 5. Where the cost actually is — and the next lever `[inf]`

Per [`uma-memory-manager.md`](./uma-memory-manager.md) finding #1: **all nine XMem functions are
setup/teardown, not per-frame hot loops.** The game builds big mapped arenas at startup, then writes into
them during play. So leonida's per-frame cost is *emulating writes into already-mapped regions* (write
tracking → shadow compare; ~2 GB/frame measured), **not** XMem API traffic. This matches the perf plan's
Layer 4 target and the active VRAM-tuning env vars in [`xmem-flag-analysis.md`](./xmem-flag-analysis.md).

**The next lever — arena classification via per-region subtags.** Step 3 of §2 already stamps each sub-region
with a distinct subtag (`0x1004/0x1404/0x8404/0x2404/0x2004`). Today leonida treats every mapped region as
potentially shared and tracks all of it. If we map those subtags to semantic roles (GPU upload vs CPU scratch
vs genuinely shared), the emulator can, **per region**, choose: keep in system RAM (no GPU tracking), push to
VRAM once, or track as shared — instead of shadow-comparing every byte of every arena. This is a *classification*
change keyed on data the game already writes, not a re-architecture, and it composes with the existing VRAM
budgeting rather than replacing it.

**Subtags are semantic category codes, not unique region IDs `[obs]`.** Across the decompiled allocators the same
subtag recurs in independent functions — `0x2004` appears in both the arena builder (`FUN_141e86440`) and the
per-resource commit (`FUN_14193de10`); `0x2404` appears in both the arena builder and the root VM init
(`FUN_141e1cf60`). Observed subtags: `0x4, 0x801, 0x1004, 0x1404, 0x2004, 0x2404, 0x8404, 0x22004,
0x42404` — most share a `…04` low byte with the high nibble varying, i.e. a hierarchical category/sub-type
encoding. **Consequence:** leonida can key its RAM-vs-VRAM policy on the *(subtag, flags)* pair at allocation time
instead of tracking per-region identity — cheaper than the current track-everything approach, and it needs no new
game-side patching.

#### Subtag → Role decode (draft policy table) `[obs]` mapping / `[inf]` role

All nine observed subtags, their allocation context, and a suggested discrete-memory policy. The **flags** column is
load-bearing: the GPU-coherent bit (`0x400000`) distinguishes genuinely shared regions from CPU-primary ones.

| Subtag | Flags | Tag | Caller(s) | Inferred role `[inf]` | Suggested policy |
|--------|-------|-----|-----------|----------------------|-----------------|
| `0x4` | `0x20402000` (coherent+2M) | `0x21` | vmemcfg, FUN_141e6c110 | **Primary master pool** (8 GB class) — the live unified-memory arena both CPU and GPU address | `shared` (track) |
| `0x801` | `0x20402000` (coherent+2M) | `3` | vmemcfg, FUN_141e6c110 | **Secondary/mirror master pool** — allocated as a pair with `0x4`, same size; likely the CPU-view or staging mirror of the primary | `shared` (track); *candidate for `ram-only` if confirmed to be a CPU-side copy* |
| `0x1004` | `0x20406000` (EXT+coherent+2M) | `0x27` | arena builder, region 1/5 | **Primary GPU resource pool** — largest arena sub-region; textures, meshes, large buffers | `vram-once` (upload at init, sparse change tracking) |
| `0x1404` | `0x20406000` (EXT+coherent+2M) | `0x27` | arena builder, region 2/5 | **Secondary GPU resources** — shaders, constant buffers, smaller per-frame data | `vram-once` |
| `0x8404` | `0x20406000` (EXT+coherent+2M) | `0x27` | arena builder, region 3/5 | **Special/system arena region** — high bit (`0x8000`) distinguishes it; possibly RT/BVH or driver-managed data | `shared` (conservative; investigate before relaxing) |
| `0x2404` | `0x20406000` / `0x20003000` | `0x27` / `0x283` | arena builder region 4/5; vmemcfg per-subsystem | **General subsystem working set** — dual appearance means the same category is instantiated with different memory characteristics in different contexts | `shared` |
| `0x2004` | `0x20406000` / `0x20003000` | `0x27` / `0x283` | arena builder region 5/5; arena_a FUN_14193de10 (per-resource commit) | **Resource staging/commit pool** — where individual GPU resources are staged before the `+0x428` vtable commit; VA-translation logic lives here | `vram-once` (staging → upload → done) |
| `0x22004` | `0x20003000` (no coherent bit) | `0x183` | vmemcfg ×3 | **CPU-primary subsystem pools** (×3) — lack the GPU-coherent flag; likely audio, physics, AI, or other CPU work queues | **`ram-only`** (no GPU tracking needed) ← *biggest potential win* |
| `0x42404` | `0x20401000` (coherent, no 2M) | `0x283` | devinit FUN_142478440 | **Device-init scratch** — 64 KB, one-time, at device creation; gone after init | `ram-only` (tiny, transient) |

**Reading the table for a leonida policy:**

1. **Immediate win (no risk):** `0x22004` ×3 + `0x42404` lack the GPU-coherent flag. If leonida skips write-tracking
   for regions allocated without bit `0x400000`, that eliminates four allocation sites (three subsystem pools + one
   scratch) from the shadow-compare path with zero risk of breaking GPU visibility — the game itself does not mark
   them as GPU-coherent.
2. **Medium win (needs validation):** Arena regions 1–2 (`0x1004`, `0x1404`) are the largest sub-regions and are
   uploaded once at init then read by the GPU. If leonida can classify them as "upload-once, track-sparse" rather than
   "shadow-compare every frame," that removes the bulk of the ~2 GB/frame compare cost.
3. **Conservative:** The two masters (`0x4`, `0x801`) and region 3 (`0x8404`) stay fully tracked until their access
   patterns are profiled in a visible-world run (post d3dcompiler fix).

> **Caveat:** the role column is inferred from (flags, tag, caller context). The *mapping* (which subtag appears at
> which call site with which flags) is `[obs]`. Before implementing the policy in leonida, a runtime trace of actual
> CPU-write vs GPU-read patterns per region (post black-screen fix) would confirm or refine rows 2–3.

| Lever | Mechanism | Status |
|-------|-----------|--------|
| VRAM budgeting (`LEONIDA_TEXTURE_BUDGET_MB`, `SPARE_CARD_MB`, `UPLOAD_AHEAD`, …) | Keep more in VRAM, pre-upload | ✅ Active (see xmem-flag-analysis.md) |
| RT off (`LEONIDA_SKIP_PIPELINES`) | Skip 1034 RT shaders | ✅ Active |
| PAGES_2M drop in `FUN_141e86440` only | 5 sites, verified stable | ✅ Applied (patch 001) |
| **Per-region subtag classification** | RAM vs VRAM vs shared, per arena region | 🔜 **Next** — needs subtag→role map (§6) then a leonida-side policy |

---

## 6. Open questions / next steps `[open]`

1. **Full decompilation of the five UMA targets** — *done* (Ghidra batch landed 2026-12-04):
   `devinit FUN_142478440`, `vmemcfg FUN_141e1cf60`, `arena_a FUN_14193de10`, and APU callers
   `FUN_140048390` / `FUN_144f20900`. Findings in the [§8 addendum](#8-addendum--full-function-decompilation-ghidra-batch-2026-12-04-obs).
2. **Map the subtags** to semantic roles — *done* (draft): all nine observed subtags are decoded in the
   [§5 policy table](#subtag--role-decode-draft-policy-table-obs-mapping-inf-role). The mapping is `[obs]`; the role
   assignments are `[inf]` and need runtime validation (CPU-write vs GPU-read trace per region) before the leonida-side
   policy is implemented. **Next:** profile a visible-world run to confirm which regions are actually CPU-written
   per-frame vs upload-once.
3. **Finish decoding** the remaining `XMemVirtualAlloc` flag bits. *(The `XMemAllocatePhysicalPages` flags are now
decoded — see §8: three values, a common base bit plus two independent option bits.)*

> Not open: the APU path is **audio-only** (Opus decoder, no GPU compute) per
> [`xmem-flag-analysis.md`](./xmem-flag-analysis.md); and there is **no central frame-rate/streaming knob** —
> the 1/60 & 1/30 constants are referenced by hundreds of engine-generic tick helpers (see
> `decomp/_frameconst_report.txt`), so pacing is not a patch target.

---

## 7. Evidence index

- Arena builder / teardown: `FUN_141e86440`, `FUN_142473090` — [`uma-memory-manager.md`](./uma-memory-manager.md).
- Physical backing helper (`XMemAllocatePhysicalPages(0x180)` + SIMD descriptor init): `FUN_1422163d0`.
- All 74 call sites, flag/tag bit decode, patch status: [`xmem-call-sites`](../research/xmem-call-sites.md) /
  [`xmem-flag-analysis.md`](./xmem-flag-analysis.md).
- Verbatim import disassembly (local, not pushed): `work/exports/xmem_callsite_map.md`.
- Full-function decompilations (local, not pushed): `work/decomp/{devinit,vmemcfg,arena_a,apu_enq1,apu_enq2}_*.c`.
- Frame-budget constant scan (dead end): local `decomp/_frameconst_report.txt`.
- Ghidra project `scarlett` (program `game_scarlett_master.exe`, image base `0x140000000`) — local, not pushed.

---

## 8. Addendum — full-function decompilation (Ghidra batch, 2026-12-04) `[obs]`

The five targeted functions were fully decompiled (`work/decomp/*.c`, local-only). Findings that refine §2–§6:

**APU is audio-only (confirms [`xmem-flag-analysis.md`](./xmem-flag-analysis.md)).** Both enqueue wrappers are
trivial — `FUN_140048390` (97 B) and `FUN_144f20900` (73 B) each build a 4-byte opcode on the stack (`5` / `2`)
and call `XApuEnqueueCommand(DAT_149ae8960, &opcode, 0)` followed by one small helper. No buffers, no descriptor
tables, no compute dispatch. This is a command queue for the Opus audio path; there is **no GPU compute to
reclaim** here.

**`vmemcfg FUN_141e1cf60` is the root of the whole VM tree.** It runs once (guard `DAT_1471bf9f8`), is gated by a
capability bitmask check (`0x1c2`), then:

1. calls **`D3D12ConfigureVirtualMemoryX(&cfg)`** — the single call site; `cfg[+4] = (computed)+2`;
2. allocates two "master" regions at flags **`0x20402000`**, tags **`0x21`** and **`3`**, each sized
   `mode << 33` (i.e. multiples of **8 GB**);
3. allocates six per-subsystem regions at flags **`0x20003000`**, tags **`0x183`/`0x283`**, subtags
   `0x22004`/`0x24004`;
4. registers teardown via `atexit(FUN_14221a4e0)`.

So the entire arena hierarchy hangs off this one function: configure-VM → two 8 GB-class masters → per-subsystem
regions. This is where a discrete-memory policy would most cleanly intercept (see §5).

**`arena_a FUN_14193de10` is a per-resource commit, not the arena builder.** (The five-region builder remains
`FUN_141e86440`, §2.) It reads resource flags from `*(u16*)(res+0xe)` / `*(byte*)(res+0x10)`, issues the `+0x428`
vtable commit, and — notably for discrete memory — contains **VA-translation logic**:
`if (base ≤ addr < base+len) addr = (addr − base) + other_base;` remapping an address between two ranges before
the `+0x428` call. Its one allocation site is `XMemVirtualAlloc(0, size, 0x20003000, 0x283, subtag=0x2004)`,
matching the §3 arg mapping exactly.

**`devinit FUN_142478440` is device + core-subsystem init.** It calls **`D3D12XboxCreateDevice(0, &desc, …,
&device)`** (feature-level field `0x20004`) storing the device in `DAT_1475df048`, checks a driver/version value
against `0xa000065f4259b`, makes an early 64 KB allocation (`XMemVirtualAlloc(0, 0x10000, 0x20401000, 0x283,
subtag=0x42404)`), and later constructs the **`XboxBvhBuilder`** (RT/BVH) from that device. This is why RT-off
(`LEONIDA_SKIP_PIPELINES`) is a first-class lever: BVH/RT is built at init, not lazily.

**`XMemAllocatePhysicalPages` flag decode `[obs]`.** Three distinct flags appear across the decompiled allocators,
each a common base bit plus two independent option bits:

| Flag | Bits | Callers |
|------|------|---------|
| `0x180` | base `0x80` + optA `0x100` | `FUN_1422163d0` (physical backing helper) |
| `0x280` | base `0x80` + optB `0x200` | `FUN_141e86440` (arena builder), `FUN_145eb2780` |
| `0x380` | base `0x80` + optA `0x100` + optB `0x200` | `FUN_141e6c110` (master-region allocator) |

The "both options" value (`0x380`) is used by the master-region path, consistent with it backing the largest
mappings.

> All of the above is consistent with — and now confirms in full-function form — the per-function table in
> [`uma-memory-manager.md`](./uma-memory-manager.md) and the flag decode in [`xmem-flag-analysis.md`](./xmem-flag-analysis.md).
