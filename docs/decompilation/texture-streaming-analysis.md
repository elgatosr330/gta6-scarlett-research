# Texture Streaming Subsystem — Binary Analysis

## Overview

GTA VI's texture streaming on Xbox uses a **demand-paging model** where physical pages are mapped into the GPU's virtual address space on demand. On PC via leonida, these page mappings become PCIe transfers.

## XMemMapPhysicalPages Call Sites (14 total)

| # | Address | Caller Function | Pattern | Purpose |
|---|---------|-----------------|---------|---------|
| 0 | 0x142216a1d | FUN_142216940 | Binary search + single page map | **Page fault handler** — maps 1 page at a time |
| 1 | 0x141e6c295 | FUN_141e6c110 | Direct call | Single page mapping |
| 2-6 | 0x141e86738-7d1 | FUN_141e86440 | 5× in sequence | Multi-page resource mapping (patched for PAGES_2M) |
| 7-10 | 0x1424730e9-11f | FUN_142473090 | 4× with page counts from globals | **Texture atlas init** — maps 4 sub-regions |
| 11 | 0x142474671 | FUN_142474660 | Single call | Resource mapping |
| 12 | 0x140b18dde | FUN_140b18dc0 | Unmap (cleanup) | **Shutdown** — unmaps physical pages |
| 13 | 0x140f2cc3e | FUN_140f2c470 | Buffer management | **Chunk allocator** — 256 KB chunks |

## Key Findings

### 1. Page Fault Handler (FUN_142216940)
```asm
; Binary search through array of 8-byte entries (page table?)
; Then maps ONE page:
    MOV EDX, 0x1          ; page count = 1
    CALL XMemMapPhysicalPages
```
- Maps individual 4 KB pages on demand
- Uses a global page directory at `0x1471b63f0`
- 16-bit counter/flag at `0x1471b6408` tracks state
- **No rate limiting visible** — maps as fast as faults arrive

### 2. Texture Atlas Init (FUN_142473090)
```asm
; Loads 6 global descriptors, converts byte sizes to page counts:
    SHR R14, 0x10         ; bytes → pages (÷4096)
    SHR RBX, 0x10
    SHR RDI, 0x10
    SHR R15, 0x10
; Maps 4 regions with flags=0:
    MOV R8D, 0            ; no special flags
    CALL XMemMapPhysicalPages  ; ×4
```
- One-time initialization of a composite texture resource
- 4 sub-regions mapped sequentially
- **No tunable constants** — sizes come from global descriptors

### 3. Chunk Allocator (FUN_140f2c470)
```asm
    MOV ESI, 0x40000      ; 256 KB chunk size
    ; Stack allocation for < 32769 entries
    ; Heap allocation for ≥ 32769 entries
```
- **256 KB (0x40000) chunk constant** appears twice
- Manages arrays of pointers (8 bytes each)
- Likely the I/O chunk size for texture file reads
- **Potential patch target**: increasing this could reduce per-chunk overhead

### 4. Cleanup (FUN_140b18dc0)
```asm
    TEST RDX, RDX         ; check if mapped
    JNE   cleanup
    CALL XMemUnmapPhysicalPages
    MOV [global], 0       ; clear pointer
```
- Simple unmap on shutdown
- Not a performance concern

## What We Did NOT Find

- **No explicit rate-limiting constants** (bytes/second, frames budget) in the MapPhysicalPages callers
- **No draw distance floats** near these functions
- **No LOD bias values** in the streaming path
- The actual streaming priority/scheduling logic is in a different part of the call graph

## Where the Rate Limiting Likely Is

The texture streaming rate is controlled by the **game's asset management system**, not the page mapping layer. The flow is:

```
[Asset Manager] → decides which textures to load (priority, distance)
     ↓
[I/O Scheduler] → reads from disk at limited rate (MB/s budget)
     ↓
[Page Mapper]   → XMemMapPhysicalPages (what we analyzed — no limit here)
     ↓
[GPU Upload]    → leonida copies to VRAM (controlled by LEONIDA_* vars)
```

The tunable constants are in the **Asset Manager** and **I/O Scheduler**, which are deeper in the call graph from the main game loop. Finding them requires:
1. A working Ghidra project (current .gpr is 0 bytes — needs re-import)
2. Tracing from `WinMain` → render loop → asset update → texture request
3. Looking for floating-point multiply constants that represent time budgets

## Recommended Next Steps for Deeper Analysis

1. **Re-import exe into Ghidra** (fresh project, full analysis ~30-60 min)
2. **Find the main game loop** — look for the function that calls Present/Flush each frame
3. **Trace asset management** — find where texture load requests are queued
4. **Look for time-based budgets** — `mulss` with small constants (0.016, 0.033, etc.)
5. **Identify the I/O rate limit** — likely a bytes-per-frame or MB-per-second constant

## Impact Assessment

Even without finding these constants, our **leonida runtime optimizations already address the PCIe bottleneck**:
- `UPLOAD_AHEAD` hides latency behind GPU work
- `WINDOWS_BAR_MB` eliminates staging copies
- `ASYNC_SUBMIT` moves preparation off the critical path
- `COPYBACK_ELIDE` skips unnecessary reads back

The binary streaming rate would provide additional headroom but is a **second-order optimization** compared to the data placement fixes already active.
