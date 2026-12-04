# GTA VI (Scarlett) — Disassembly Analysis Notes

**Date:** 2026-12-04  
**Method:** Python + capstone 5.0.9 disassembly of .text section (97 MB, 363K functions per Ghidra)  
**Scope:** Top 8 largest functions + 8 medium functions in early .text

## Summary

Raw x86-64 disassembly of 16 target functions reveals the following architectural patterns:

### Large Functions (62–130 KB, no FPU/SIMD)

| Address | Size | Pattern | Likely Role |
|---------|------|---------|-------------|
| 0x141F45850 | 129,632 B | Repeated calls to `0x141d07dd0` with hash constants (0x637ffc2f, 0x50cae6be, ...) storing results at object+0x6f4..0x70c | **String interning / property table constructor** — initializes ~50 named fields via FNV-style hash lookup |
| 0x141F28180 | 120,524 B | Same call pattern to `0x141d07dd0`, 17 unique targets | **Second property table** (likely a different subsystem's named fields) |
| 0x140096F50 | 93,281 B | Only 2 call targets, heavy FPU/SIMD, no loops visible in first 8KB | **Large inlined math kernel** — possibly collision/physics or shader parameter packing |
| 0x141F128F0 | 88,196 B | 20 unique call targets, no FPU | **Data structure manager** (allocation/deallocation patterns) |

### Medium Functions (11–21 KB, FPU/SIMD present)

| Address | Size | Calls | Pattern |
|---------|------|-------|---------|
| 0x14000F7B0 | 16,008 B | 3 targets | SIMD math with minimal external calls — **inlined vector/matrix ops** |
| 0x140040EC0 | 20,562 B | 20 targets | Mixed FPU + object field access — **entity/component update** |
| 0x1401C3760 | 11,478 B | 4 targets | SIMD-heavy, few calls — **transform/animation math** |
| 0x1401C71A0 | 13,137 B | 5 targets | Similar to above with array iteration |
| 0x1401D04D0 | 12,795 B | 19 targets | **Dynamic array processing** — bounds-checked iteration (`word [obj+0x10e]` count, `qword [obj+0xa0]` capacity), SIMD element ops. Likely per-entity component update (physics/animation) |
| 0x1401F7500 | 20,660 B | 20 targets | Complex object graph traversal with FPU — **scene/graph update** |
| 0x14029C7E0 | 15,513 B | 2 targets | Pure SIMD computation — **math utility (large inlined)** |
| 0x14030C4C0 | 17,727 B | 10 targets | Mixed data access + FPU — **state machine / logic update** |

## Key Observations

1. **No direct D3D API calls in any function.** All rendering goes through indirect function pointers (vtable dispatch or HAL abstraction layer), consistent with the Xbox kernel's memory protection model where the GPU driver is not directly addressable.

2. **Hash-based property system:** The two largest functions are constructors that populate object fields via a hash lookup helper (`0x141d07dd0`). This is the engine's "named property" system — likely how game systems reference each other by string name at runtime (similar to Unity's `FindProperty` or Unreal's `FindPropertyHandle`).

3. **SIMD-heavy game logic:** The medium functions in the 0x1400xxxxx–0x1403xxxxx range are dominated by AVX/SSE operations (`vmovaps`, `vmovss`, xmm register shuffling). This is where per-frame entity updates, physics, and animation happen.

4. **Dynamic array pattern:** Repeated throughout — objects store `{count: u16, capacity: u32, data_ptr: u64}` at fixed offsets (0x98/0xa0/0x10c/0x10e). This is the engine's growable array type.

5. **No string literals in code sections** — all strings are in .rdata and referenced by pointer, consistent with a stripped binary (no PDB).

## What We Cannot Determine Without Symbols

- Exact function names / class hierarchy
- Which specific game system each function belongs to (rendering vs physics vs AI)
- Call graph relationships (who calls whom)
- Data structure layouts beyond what's inferable from access patterns

## Next Steps for Deeper Analysis

1. **Ghidra decompiler** (blocked): The headless script API in Ghidra 12.1.4 cannot resolve `decompileFunction()`. Need pre-compiled Java script or GUI session.
2. **rizin/radare2** (blocked): Requires `sudo dnf install rizin` — no sudo access in this environment.
3. **Cross-reference with leonida source:** The HAL API calls that leonida implements (D3D12XboxCreateDevice, XMemVirtualAlloc, etc.) give us the external interface. Internal functions call these through the kernel's syscall layer, not directly.
4. **String cross-referencing:** Map .rdata strings to their referencing code addresses to identify subsystem boundaries.

## DMCA Note

This document contains only architectural observations (instruction patterns, data structure layouts, call counts). No game code is reproduced. All addresses refer to the retail binary's virtual address space for research purposes.
