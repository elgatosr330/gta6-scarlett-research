# Memory / XMem (Unified Memory) — focus analysis

**Why this matters.** The game targets Xbox, where CPU and GPU share one physical memory pool
(unified memory / UMA). The engine allocates render + simulation resources through the `XMem*` API
and assumes the GPU can read/write them in place. On a PC with **discrete** GPU VRAM + system RAM there
is no such shared pool, so the port (leonida) must *emulate* it: track which pages live where and copy
between host memory and VRAM every frame. The leonida runtime logs confirm this is the dominant cost
(`copies per frame`, `refreshes ~5 GB`, `watches ~400 ms checking ~4.4 GB`). **This subsystem is therefore
the primary target for breaking the 10–15 FPS barrier.**

## The complete XMem API surface (observed)

Every `XMem*` symbol referenced anywhere in the binary, with call-site counts:

| Symbol | refs | Inferred role |
|--------|-----:|---------------|
| `XMemVirtualAlloc` | 45 | Reserve a virtual address range inside the unified arena |
| `XMemMapPhysicalPages` | 26 | Map physical pages into that VA — **the UMA core** (CPU+GPU see one buffer) |
| `XMemFree` | 19 | Free an allocation |
| `XMemAllocatePhysicalPages` | 16 | Pull N physical pages from the unified pool |
| `XMemAlloc` | 16 | General allocator |
| `XMemGetWorkingSetStatistics` | 14 | Query working-set size / eviction pressure |
| `XMemMapPhysicalPagesScatter` | 13 | Scatter-map a set of physical pages |
| `XMemFreePhysicalPages` | 13 | Return physical pages to the pool |
| `XMemTransferMemory` | 7 | **Move data between CPU/GPU domains** — the copy a discrete port must reproduce |
| `XMemIsToolsMemAvailable` | 7 | Query tool/debug memory availability |
| `XMemAllocDefault` / `XMemFreeDefault` | 4 / 4 | Default-heap alloc/free |

These **12 functions are the entire unified-memory boundary** of the game. Everything the engine does to
memory funnels through them. A discrete-GPU optimization is, at its core, a strategy for making these
calls cheap (pin hot resources in VRAM, stop churning the working set, turn redundant transfers into no-ops).

## Key functions (observed)

| Address | size | deg (in/out) | What it does |
|---------|-----:|--------------|--------------|
| `0x145f3fcc0` … `0x145f3fda0` | 6 each | — | **Import thunks** for the whole XMem API (`VirtualAlloc`, `AllocatePhysicalPages`, `MapPhysicalPages[Scatter]`, `FreePhysicalPages`, `GetWorkingSetStatistics`, `IsToolsMemAvailable`, `TransferMemory`, `Alloc/FreeDefault`, `Alloc/Free`). One `jmp [IAT]` each — the single place all UMA entry points land. |
| `0x142473090` | 303 | 2 / 3 | **UMA physical-page teardown**: reads four page ranges, calls `XMemMapPhysicalPages` on each then `XMemFreePhysicalPages`, and `VirtualFree`s the backing VA. The inverse of arena setup. |
| `0x141e1cf60` / `0x141e86440` / `0x141e6c110` | 951–1677 | 1 / 3–10 | **`XMemVirtualAlloc` wrappers** — three variants that reserve arena VA (the top of the alloc path). |
| `0x1422163d0` | 1392 | 1 / 1 | Combines `XMemAllocatePhysicalPages` with a `VirtualAlloc` — physical-page acquisition + VA binding. |
| `0x1455fde00` | 4102 | 2 / 21 | **Memory telemetry reporter**: fills a `_MEMORYSTATUSEX`, formats `system.memory.total`, `memory.load_percent`, `system.memory.swap.free/total`. High out-degree (21) — feeds many stat consumers. |
| `0x142478440` | 4674 | 2 / 36 | **Renderer bootstrap** (see rendering.md): creates the D3D12 device, references `XboxBvhBuilder`, and reserves XMem arena — the point where UMA + renderer init meet. |

## How UMA maps to the discrete-GPU copy problem (inferred)

The engine's mental model, reconstructed from these call sites:

1. **Reserve** a big VA range once (`XMemVirtualAlloc`) at startup.
2. **Back it on demand** with physical pages (`XMemAllocatePhysicalPages` + `XMemMapPhysicalPages`).
   On Xbox the GPU addresses those same pages directly — zero copy.
3. **Transfer** between CPU-visible and GPU-visible domains only when a resource changes owner
   (`XMemTransferMemory`) — rare on UMA because both sides share the page.
4. **Evict** under pressure via the working set (`XMemGetWorkingSetStatistics` + `FreePhysicalPages`).

On discrete hardware, step 2's "GPU sees it directly" is false: the port must keep a shadow of which
mapped pages are resident in VRAM and issue real copies on every map/transfer. The per-frame copy volume
in the leonida logs is the direct consequence. **Lever:** if we can identify *which* XMem-backed resources
are hot (touched every frame) vs cold, pin the hot set permanently in VRAM and stop re-mapping/re-copying it,
the `refreshes`/`watches` cost collapses. The telemetry function (`0x1455fde00`) and working-set stats are
the instrumentation hooks for measuring that split.

### The working-set pressure monitor (`0x142474500`, observed)

`FUN_142474500` is the game's own **memory-pressure / working-set telemetry** path — a concrete example of
how step 4 (evict-under-pressure) is driven:

- Calls `XMemGetWorkingSetStatistics(0x20000001, &stats)` to read a working-set counter.
- If the delta between two stat fields exceeds **`0x6400000` (~100 MB)**, it snapshots 128 bytes of memory
  counters (from `DAT_14a9438*`) into an `XMemAlloc(0x80, …)` struct and reports them through a registered
  callback (`FUN_142474630`), then frees the temp buffer.
- Gated by a one-shot flag (`DAT_14a943999`) and wrapped in `SetUnhandledExceptionFilter` — i.e. it is a
  **defensive, non-per-frame** monitor, not a hot loop.

**Port implication (inferred):** the game *queries* working-set stats and thresholds on a ~100 MB delta,
so it does not poll every frame. The cost risk for a discrete-GPU port is therefore in how leonida
*implements* `XMemGetWorkingSetStatistics` (does it scan arena/shadow state per call?) rather than in this
caller. If that query is made cheap, the pressure monitor stays free.

## How the unified-memory model is actually established (observed — caller trace)

Tracing *who calls* each XMem API across all 364k functions gives the real picture:

- **`0x141e1cf60`** (size 1677, in-degree 10) is the **UMA setup function**. It gates on a GPU-tier/capability value (`FUN_1455deb88`), computes an arena size of `flags << 0x21` (**N × 2 MB**), then calls **`D3D12ConfigureVirtualMemoryX(config)`** — the Xbox D3D12 extension that makes the GPU's address space *be* the XMem arena. It then reserves **two** VA ranges via `XMemVirtualAlloc` (flags `0x21` and `3`) → a split arena, and wires up TLS + `atexit` cleanup.
- **`0x14193de10`** (size 1481, in-degree 11) is the **per-resource allocation/binding hub**: it takes a resource struct + descriptor, reserves VA (`XMemVirtualAlloc`) and binds fields at fixed offsets. Eleven callers feed resources into the arena through it.
- **`XMemTransferMemory` has essentially one real caller** (`0x142215fd0`). The game almost never issues an explicit CPU↔GPU transfer — on UMA it doesn't need to.

### Consequence for the discrete-GPU port (inferred, high confidence)

The game's contract is simple: *"give me one unified arena of size N×2 MB and let the GPU address it in place."* It then allocates resources into that arena (`0x14193de10`) and **never copies** — because on Xbox the copy is free. On a PC with separate VRAM + RAM, there is no such shared arena, so **the entire per-frame copy cost lives inside leonida's emulation of `D3D12ConfigureVirtualMemoryX` / XMem**, not in any patchable game transfer call (there are ~none to patch).

That reframes the optimization: the win is in making the port's arena backing *smart* — pin the hot resource set permanently in VRAM, stop re-mapping/re-copying pages that never leave VRAM, and shrink the working-set churn that forces the ~5 GB/frame refresh seen in the runtime logs. The two levers are (a) the arena size/flags chosen at `0x141e1cf60`, and (b) leonida's page-residency policy for that arena.

**Concrete game-side surface — terrain virtual texturing (`0x1432860d0`, observed):** the terrain VT pool/page
initializer (see [rendering.md](rendering.md)) allocates its GPU resource and 2 KB control block through this same arena
path. Virtual texturing is a prime consumer of page-residency churn: it streams terrain pages in/out of VRAM
continuously, so on a discrete GPU under leonida it is the leading candidate for the "pin hot pages" policy — the game
allocates and faults; leonida decides what stays resident.

## Next steps (for the optimization thread)

- Read what `FUN_1455deb88()` / `FUN_140075140()` return on this hardware → exact arena size + the two VA-range flags (`0x21` vs `3`) at `0x141e1cf60`.
- Cross-reference `0x14193de10`'s 11 callers with the render-target registry (rendering.md) to identify which G-buffer/RT resources are XMem-backed and hot.
- Confirm against leonida's copy stats which arena pages map to the ~5 GB/frame refresh volume; that split is what to pin in VRAM.
