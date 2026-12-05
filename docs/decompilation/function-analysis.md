# Function Analysis — Statistics & Methodology

**Date:** 2026-12-04  
**Method:** Capstone 5.0.7 full disassembly + call/jmp target collection

## Detection Methodology

Function entry points were identified by collecting all unique immediate targets of `call` and `jmp` instructions within `.text`. This is a conservative approach that:
- Catches all directly-called functions
- Misses functions only reachable via computed jumps (jump tables, function pointers)
- May over-count if data is misinterpreted as code (linear sweep artifact)

## Statistics

| Metric | Value |
|--------|-------|
| Total `.text` size | 95.2 MB |
| Total instructions disassembled | 21,611,985 |
| Unique function entry points | **585,170** |
| Average function size | 171 bytes |
| Median function size | 80 bytes |
| Largest function | 195.4 KB (200,108 bytes) |
| Smallest function | 1 byte (thunk/stub) |

## Size Distribution

| Size Range | Count | % |
|------------|-------|---|
| < 32 B | ~150,000+ | ~25% |
| 32–128 B | ~50,000 | ~9% |
| 128 B – 1 KB | ~30,000 | ~5% |
| 1–4 KB | ~490 | <0.1% |
| 4–16 KB | ~225 | <0.1% |
| 16–64 KB | ~500+ | <0.1% |
| > 64 KB | (large engine systems) | — |

The large number of tiny functions (<32 bytes) is consistent with:
- Inlined helper stubs
- Thunk/trampoline functions for position-independent calling
- Compiler-generated wrapper functions
- C++ operator overloads and accessors

## Comparison with Ghidra

A prior Ghidra headless analysis identified ~363,000 functions. The discrepancy (585K vs 363K) is expected:
- Ghidra uses flow-sensitive analysis (only counts reachable, valid code paths)
- Our method counts all call targets (includes some false positives from data-as-code)
- Ghidra merges tail-call chains; we count each entry separately

## Output Format

Per-function disassembly is stored in 59 group files (10,000 functions per file):
```
functions/funcs_XXX_0xYYYY.asm
```

Each function entry:
```
========================================================================
; FUNCTION @ 0xADDRESS (size: N bytes)
========================================================================
  0xADDR: mnemonic operands
  ...
```
