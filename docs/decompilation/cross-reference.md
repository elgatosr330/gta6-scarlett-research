# String & Data Cross-Reference Analysis

**Date:** 2026-12-04  
**Method:** `lea [rip+disp32]` instruction scanning + string extraction

## .rdata String Extraction

- **Total printable strings (≥6 chars):** 20,114
- **String categories:**
  - File paths / config refs: 4,907
  - Class/identifier names: 9,700
  - Format strings: 38
  - Other: 5,469

## Code→Data References

| Metric | Value |
|--------|-------|
| Total `lea [rip+disp]` → `.rdata` references | 71,930 |
| Unique `.rdata` addresses referenced | 33,388 |
| Matched to known printable strings | 77 |
| Referenced by 20+ functions | 183 addresses |
| Referenced by 6–20 functions | 551 addresses |

## Key Finding: Most .rdata Refs Are NOT Strings

Only 77 of 33,388 referenced addresses matched extracted strings. The vast majority point to:
1. **Code thunks/stubs** — The top-referenced addresses contain machine code (AVX instructions, atomic ops, jump trampolines). The linker places read-only code fragments in `.rdata` for position-independent dispatch.
2. **Type descriptors / constant tables** — Structured data used by the engine's type system
3. **Lookup tables** — Hash tables, dispatch arrays, configuration constants

## VTable Analysis

**No traditional C++ vtables were found** in any section:
- 8-byte absolute pointer arrays in `.rdata`: 0
- 8-byte absolute pointer arrays in `.data`: 0
- 4-byte RVA arrays in `.rdata` (≥4 entries): 171 (max 6 slots — likely jump tables, not vtables)

### Implication

The RAGE engine does **not** use standard C++ virtual inheritance for its core object system. Instead it employs:
- Explicit function pointer structs (C-style polymorphism)
- Component-based architecture with direct method calls
- Runtime-generated dispatch where needed

This is architecturally significant for the PC port: there are no vtables to patch or redirect. Polymorphic behavior is handled through explicit function pointers that leonida can intercept at the call site.

## Top Referenced .rdata Addresses (Core Infrastructure)

| Rank | Offset | Ref Count | Content Type |
|------|--------|-----------|--------------|
| 1 | `0x84C43B` | 905 funcs | Code thunk (string/hash operation) |
| 2 | `0x7E6990` | 526 funcs | Code stub (dispatch helper) |
| 3 | `0x8397DA` | 395 funcs | Code fragment |
| 4 | `0x7D3498` | 237 funcs | Data/table |
| 5 | `0x756200` | 232 funcs | Data/table |

The 905-function reference count on the top address suggests a core utility (likely string hashing or memory tagging) called from nearly every subsystem.
