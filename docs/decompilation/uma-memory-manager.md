# UMA Memory-Manager Subsystem — Decompiled Analysis (GTA VI / Scarlett)

## Overview

Full decompilation of the unified-memory (UMA) allocation subsystem in
`game_scarlett_master.exe` (v1.0.2.1-CYBERLEEK). All 9 functions that call the
physical-page XMem APIs were decompiled with Ghidra 12.1.4 headless and analyzed.

**Why this matters:** on Xbox, CPU and GPU share one physical memory pool — the
game builds large mapped arenas at startup and writes to them freely. On a PC
with discrete RAM + VRAM, leonida must *emulate* that unity: every write into a
mapped region is tracked, shadow-compared (~2 GB/frame measured), and kept
coherent across dual VA views. Understanding exactly which regions the game
maps — and when — tells us where the emulation cost comes from and what can be
patched away.

**Source:** Ghidra 12.1.4 headless, project `scarlett_fs`, scripts
`DecompileMemMgr.java` + `FindCallers.java` (see `tools/ghidra/`)
**Binary:** `game_scarlett_master.exe` (image base 0x140000000)
**Date:** 2026-12-02

## Subsystem Map

| Function | Size | Role | XMem calls |
|---|---|---|---|
| `FUN_142215fd0` | 221 B | **16 MB staging DMA transfer** (one-shot) | `XMemTransferMemory(1, 0x1000000)` + working-set checks on heap `0x2000000a` |
| `FUN_142216390` | 45 B | VA reservation wrapper (tag `0x21`) | `XMemVirtualAlloc(size, 0x20402000)` |
| `FUN_1422163d0` | 1.4 KB | Physical page **pool builder** + AVX-512 descriptor init (one-time) | `XMemAllocatePhysicalPages(0x180, n, arr)` |
| `FUN_142216940` | 287 B | **Single-page allocator**: sorted free-list pop → map one 64 KB page | `XMemMapPhysicalPages(addr, 1)` per alloc |
| `FUN_141e6c110` | 951 B | **Dual-heap streaming pool** (CPU + GPU VA views over same physical pages) | 2× `XMemVirtualAlloc`, `XMemAllocatePhysicalPages(0x380)`, full-pool map, resource registration |
| `FUN_141e86440` | 1.2 KB | **5-segment UMA arena builder**: reserve → carve → re-reserve → alloc pages → map ×5 → GPU-heap register | `XMemAllocatePhysicalPages(0x280)`, 5× `XMemMapPhysicalPages` |
| `FUN_145eb2780` | 63 B | Arena page-allocation step (tag `0x280`) | `XMemAllocatePhysicalPages(0x280)` |
| `FUN_142473090` | 303 B | **Arena teardown**: unmap ×5 → free pages → release VA | 5× `XMemMapPhysicalPages(addr, n, 0)`, `XMemFreePhysicalPages` |
| `FUN_142474660` | 33 B | Single-page map wrapper | `XMemMapPhysicalPages(addr, 1)` |

## Key Findings

### 1. All UMA paths are setup/teardown — not per-frame hot loops

None of the 9 functions contain a per-frame loop. The game's unified-memory
usage model is: **build big mapped arenas at startup** (5-segment arena,
dual-heap streaming pool), then write to those regions during gameplay. The
per-frame cost in leonida therefore comes from *emulating writes into already
mapped regions* (write tracking → shadow compare), not from XMem API traffic.

This confirms the perf plan's Layer 4 target: the ~2 GB/frame shadow-compare
cost is driven by the *size and write pattern of the mapped arenas*, which we
now know precisely.

### 2. The 16 MB `XMemTransferMemory` is a one-shot staging DMA

`FUN_142215fd0` sequence:

```c
if (!XMemIsToolsMemAvailable()) crash;
if (XMemGetWorkingSetStatistics(0x2000000a) == 0) crash;   // heap #10 check
FUN_140004b40(&DAT_1471bfa10);                              // prep/flush
if (XMemGetWorkingSetStatistics(0x2000000a) == 0) crash;    // re-check
if (XMemTransferMemory(/*type=*/1, /*size=*/0x1000000) != 0) {
    FUN_144d9dab0(&DAT_1471bfa10);                          // post-success cleanup
} else crash;
```

The size is a **hardcoded 16 MB** (`MOV EDX, 0x1000000` at `0x14221608e`,
aligned to 2 MB boundaries in the asm). On Xbox this moves a staging block
between CPU/GPU memory pools. Under leonida both "pools" alias the same RAM, so
the transfer is a **redundant 16 MB memcpy** plus two working-set flushes that
force state syncs.

**Patch candidate P1 (highest value / lowest risk):** stub `FUN_142215fd0` to
return success immediately (`mov eax, 1; ret`). All 6 direct call sites and the
indirect function-pointer-table dispatch get consistent no-op behavior. Data is
already coherent in leonida's single backing store, so skipping the copy should
be safe — *verify with a gameplay test after patching*.

### 3. Dual-heap pattern doubles write-tracking surface

`FUN_141e6c110` (singleton) creates **two VA views of the same physical pages**:

```c
heapA = XMemVirtualAlloc(0, size, 0x20402000, tag=0x21, subtag=4);   // view A
heapB = XMemVirtualAlloc(0, size, 0x20402000, tag=3,  subtag=0x801); // view B
...
XMemAllocatePhysicalPages(0x380, &pageCount, physArray);             // one pool
XMemMapPhysicalPages(region, pageCount, physArray);                  // map all
// register with resource manager (vtable +0x250), then setup (+0x40)
```

This is the classic UMA double-map: the game reads through one view and writes
through the other. leonida must track writes on **both** ranges and keep them
coherent — structurally doubling the shadow-compare surface for this pool. Not
patchable without breaking game assumptions, but it explains why compare cost
scales with streaming-pool size (a lever for `LEONIDA_*` tuning / future patch).

### 4. Single-page allocation is a per-64 KB-API-call path

`FUN_142216940`: pop from sorted free list → `XMemMapPhysicalPages(addr, 1)` →
descriptor update. Every 64 KB page the game allocates at runtime (streaming
growth) costs one full XMem map call through leonida's emulation (page-table
update + tracking registration). Two adjacent call sites (`0x14004c0ad`,
`0x14004c0c1`) suggest a tight alloc loop in the caller.

### 5. Arena lifecycle is clean and symmetric

Builder `FUN_141e86440` (reserve → carve 5 segments with `VirtualFree` →
re-reserve each with flags `0x20406000` tag `0x27` → one bulk physical alloc
tag `0x280` → map 5 slices → register) has an exact mirror in teardown
`FUN_142473090` (unmap ×5 with null phys-array → free pages → release VA).
The arena's global state lives at `DAT_1475df1xx`. No per-frame activity.

## Call Sites (direct)

| Target | Direct callers | Notes |
|---|---|---|
| `FUN_142215fd0` (DMA) | 6: `FUN_141662430`, `FUN_141b98040`, `FUN_141c09750`, `FUN_1428c8220` + `FUN_1428c82e0` (pair, 99 B apart), `FUN_145cd3c20` | + function-pointer table at `0x14acd0658` (indirect dispatch) |
| `FUN_142216390` (VA wrap) | 5: `FUN_141895e90`, `FUN_1416cbe00`, `FUN_141b7fb40`, `FUN_1458405b0`, `FUN_145aebd40` | + table ref |
| `FUN_1422163d0` (pool build) | 1: `FUN_142240da0` | startup-only |
| `FUN_142216940` (page alloc) | 2 adjacent calls in **one** function: `FUN_14004c030` (`0x14004c0ad`, `0x14004c0c1`) | tight alloc loop confirmed |
| `FUN_141e6c110` (dual heap) | 1: `FUN_145c4ceb0` | singleton, startup-only |
| `FUN_141e86440` (arena build) | 1: `FUN_145c5ff00` | startup-only |
| `FUN_145eb2780` (arena pages) | 1: `FUN_141d488a0` | startup-only |
| `FUN_142473090` (teardown) | 3: `FUN_142481c30`, `FUN_14248b570`, + anon site `0x142472460` | shutdown/reload paths |
| `FUN_142474660` (page map) | 1: `FUN_142473e20` | — |

## Patch Status (vs. current known-good set in `patches/all-combined.json`)

| Candidate | Status |
|---|---|
| **P1** — NOP the 16 MB DMA (`CALL XMemTransferMemory` @ RVA `0x221608e` → `MOV EAX,1`) | **ALREADY APPLIED** (patch #5 in all-combined; see `patches/002-nop-xmem-transfer-memory.json`). The working prototype runs with it. |
| GPU-reachable bit (`0x20000000`) dropped from the 5 arena segments (FUN_141e86440) | **ALREADY APPLIED** (patches #0–4). |
| PAGES_2M drops at the other 17 XMemVirtualAlloc sites (`patches/004-drop-pages-2m-batch2.json`) | **REVERTED — DO NOT APPLY.** The full 23-patch exe crashed instantly at boot under leonida. Root cause: `PAGES_2M` (0x20000000) is not a perf flag in leonida's xmem emulation — it selects **64 KiB AWE-memory page granularity** (`d3d12/crates/leonida-hle/src/modules/xmem.rs`: "With PAGES_2M: 64 KiB pages; the host reads it as AWE memory"; placeholder alignment depends on it). Dropping it changes the placeholder/VA layout, so the ~6 GB arena mapping at `0x1100200000` fails with "a run of physical pages did not fit one placeholder" → "mapping physical pages failed (not a placeholder?)" → exception 0x80000003. The known-good set is the 6 patches in `all-combined.json`. |

## Steady-State Conclusion (the key finding)

With P1 and the known-good flag-stripping patches **in effect**, the game still spends
~2 GB/frame in leonida's shadow-compare path (measured: 368 ranges, ~216 ms in
lists' steps — see `docs/research/perf-optimization-plan.md`). Combined with this
decompilation showing **every XMem arena is built once at startup and never
touched per-frame**, the conclusion is:

> **The game's XMem/UMA layer is not the per-frame hot path.** The steady-state
> shadow-compare cost is driven by leonida's D3D12 buffer write-tracking (render
> targets, G-buffer, UAVs), not by unified-memory arena emulation. Further
> game-binary patching of XMem paths has diminishing returns; the next attack
> surface is **leonida-side** (write-tracking granularity, shadow-copy offload —
> `LEONIDA_SHADOW_GPU=1` in launch v6 — and D3D12 resource tracking knobs).

Remaining game-side candidates (lower priority):

| # | Target | Change | Expected gain | Risk |
|---|---|---|---|---|
| P2 | `FUN_14004c030` (tight loop calling single-page alloc `FUN_142216940`) | Investigate batching of per-64 KB page maps during streaming growth | Reduces XMem map-call frequency at runtime | Medium — needs caller analysis first |
| P3 | Dual-heap pool (`FUN_141e6c110`, called from `FUN_145c4ceb0`) | Shrink pool size args → cuts dual-view tracking surface proportionally | Linear in pool size | Medium — too small breaks streaming; measure first |
| P4 | `XMemMapPhysicalPagesScatter` callers (2 sites, not yet decompiled) | Map + assess scatter-map usage pattern | Unknown until analyzed | Low |

## Method Notes (Ghidra 12 headless gotchas)

- **Must use `-noanalysis`** with `-process`: the repaired `.gpr` marks the
  program unanalyzed, so without it every run re-runs full auto-analysis on the
  ~10 GB binary (30+ min) before scripts execute. With `-noanalysis`, load +
  script takes ~2–4 min.
- Ghidra 12 removed `GhidraScript.decompileFunction()` / `findExternalSymbol()`:
  use `DecompInterface.openProgram(currentProgram)` +
  `decomp.decompileFunction(Function, int, TaskMonitor)`, and hardcode call-site
  addresses from prior reference analysis.
- Scripts must be a `public class X extends GhidraScript` with the code in
  `run()` — bare top-level code fails to compile.
- `AddressSetView` has no size method: use
  `(int)(f.getBody().getMaxAddress().subtract(f.getBody().getMinAddress()) + 1)`.
- Compile-check scripts locally first:
  `javac -proc:none -cp "$(find Ghidra -name '*.jar' | tr '\n' ':')" script.java`
  catches API drift in <1 s vs a ~3 min headless cycle.
