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

## Next steps (for the optimization thread)

- Trace the callers of `XMemMapPhysicalPages` / `XMemTransferMemory` to enumerate *what* gets mapped/transferred per frame.
- Cross-reference with the render-target registry (rendering.md) to see which G-buffer/RT resources are XMem-backed and hot.
- Confirm against leonida's copy stats which of these map to the ~5 GB/frame refresh volume.
