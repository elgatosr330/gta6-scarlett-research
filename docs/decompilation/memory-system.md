# Unified Memory System (XMem) — Call Site Analysis

**Date:** 2026-12-04  
**Method:** Static disassembly + IAT call site resolution

## XMem API Surface (12 functions from xmem.dll)

| Function | IAT Slot VA | Call Sites | Purpose |
|----------|-------------|------------|---------|
| `XMemAlloc` | `0x146793A00` | 2 | Allocate from unified heap |
| `XMemAllocatePhysicalPages` | `0x146793A10` | 1 | Allocate specific physical pages |
| `XMemAllocDefault` | `0x146793A08` | 0* | Default-heap allocation |
| `XMemFree` | `0x146793A18` | 0* | Free unified memory |
| `XMemFreeDefault` | `0x146793A20` | 4 | Free from default heap |
| `XMemFreePhysicalPages` | `0x146793A28` | 0* | Release physical pages |
| `XMemGetWorkingSetStatistics` | `0x146793A30` | 0* | Query memory stats |
| `XMemIsToolsMemAvailable` | `0x146793A38` | 0* | Debug/tools memory check |
| `XMemMapPhysicalPages` | `0x146793A40` | 0* | Map physical→virtual |
| `XMemMapPhysicalPagesScatter` | `0x146793A48` | 0* | Scatter-map pages |
| `XMemTransferMemory` | `0x146793A50` | 1 | Transfer between pools |
| `XMemVirtualAlloc` | `0x146793A58` | 7 | Virtual alloc in unified space |

\* Zero direct IAT call sites found — likely called through function pointers or internal wrappers.

## D3D12 Xbox Memory Configuration

| Function | IAT Slot VA | Call Site | Significance |
|----------|-------------|-----------|--------------|
| `D3D12ConfigureVirtualMemoryX` | `0x146793C08` | `0x1428C894E` | **THE** unified memory setup call |
| `D3D12XboxCreateDevice` | `0x146793C18` | `0x145CD3F03` | Device creation (Xbox path) |

### D3D12ConfigureVirtualMemoryX Context

The single call site at `0x1428C894E` is in a function that:
1. Allocates a 0x420-byte stack frame
2. Makes two initialization calls (likely struct setup)
3. Calls the IAT slot with `r8d = 3` (configuration mode/flag)
4. Checks the return value (success/failure)

This is where the game tells the D3D12 runtime to configure its virtual address space for Xbox unified memory. On PC, leonida intercepts this and sets up a split CPU/GPU memory scheme instead.

## XMemVirtualAlloc Call Cluster (7 sites)

The 7 `XMemVirtualAlloc` calls are concentrated in two regions:
- **Region A:** `0x141B3396E` (1 site) — early initialization
- **Region B:** `0x14220A97A` – `0x14220B102` (5+ sites) — resource allocation loop

This pattern suggests:
- Region A: Initial heap/arena setup at startup
- Region B: Per-resource or per-frame allocation from the unified virtual space

## XMemAllocatePhysicalPages + XMemTransferMemory Pair

Both called from the same function region (`0x1455E4E2E` and `0x1455E5629`):
- Allocate physical pages → transfer to GPU-visible region
- This is the explicit CPU→GPU memory migration path
- On Xbox: no-op (already unified)  
- On PC: **this is where the bandwidth bottleneck hits**

## PC Port Implications

| Xbox Behavior | PC Translation Needed | Bottleneck? |
|---------------|----------------------|-------------|
| Single unified address space | Split CPU heap + GPU VRAM | Yes — copies |
| `XMemVirtualAlloc` → any size | Must pre-allocate GPU heaps | Planning |
| `XMemTransferMemory` → implicit | Explicit `CopyResource` / map | **Major** |
| `XMemMapPhysicalPages` → direct | Shared heap or explicit upload | Moderate |
| Zero copy CPU↔GPU | Double-buffering + async copies | **Major** |

The 7 `XMemVirtualAlloc` sites and the `TransferMemory` call are the primary targets for leonida's memory translation strategy.
