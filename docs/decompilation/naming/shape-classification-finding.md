# Structural shape classification of the unnamed batch

**Date:** 2026-12-08 · **Tool:** `tools/shape_classify.py` · **Corpus:** 364,130 functions

## Problem

220,159 functions in the problem log were a flat "unlabeled" mass. They are
mostly leaf code: no strings, no imports, often no calls. Pattern-matching on
API names cannot touch them. The only remaining signal is the **shape** of the
decompiled body.

## Method

`shape_classify.py classify` normalizes every unnamed function body into an
operation skeleton:

- string literals → `S`, numeric constants → `C`
- `FUN_xxx` calls → `FUN`, `DAT_xxx` refs → `DAT`
- all other identifiers → `V` (C keywords/type names kept)
- whitespace collapsed per line

The bucket key is **shape hash + data-reference set** (from `_scan.tsv`'s
`dat_sig` column). Same shape *and* same globals touched ⇒ same generated
family — e.g. all accessors of one table land together.

Result: 220,159 functions → 170,607 distinct buckets, but the hot tail is
highly structured. Top buckets cover ~11% of the batch; the long tail is
genuinely diverse leaf code (bit twiddling, one-off getters) that resists
mechanical naming and stays in the problem log until semantic analysis.

## What the top buckets are (observed)

| bucket | count | hotness | pattern |
|---|---|---|---|
| `gen_alloc_init` | 6,899 | 10,027 | `alloc(size,align); if(p){init(p);} return p;` — generated object constructors |
| `gen_magic_tag_writer` | 571 | 1,949 | `*p = <magic const>;` — type-tag/vtable-id writers |
| `gen_index_calc` | 438 | 438 | multi-step index arithmetic |
| `gen_field_setter32` | 337 | 1,268 | `*(p+off) = param;` |
| `gen_call_pair` | 278 | 748 | two-call forwarders |
| `gen_field_offset_getter` | 267 | 3,257 | `return p + const;` |
| `gen_vtable_tag_init` | 210 | 575 | vtable ptr + magic dword |
| `gen_vtable_init` | 209 | 941 | `*p = &LAB_xxx;` |
| `gen_call_pair_void` | 205 | 261 | two void-call forwarders |
| `gen_vtable_init_with_size` | 199 | 693 | vtable ptr + size field |
| `gen_field_zero32` | 178 | 806 | `*(p+off) = 0;` |

Single-member hot buckets worth naming individually (all handle-table
accessors of `DAT_147c331c8`, a byte-array state table indexed by a 17-bit
handle, `param & 0x1ffff`):

- `0x144da28f0` — `handle_state_test_eq2`: `(table[h] & 3) == 2`, called 1,604×
- `0x144e238f0` — `handle_state_bit_test`: `(table[h] & 2) >> 1`, called 1,502×
- `0x1450bb780` — `paged_array_resolver`: 5-bit page field (`param >> 0x11 & 0x1f`)
  × 0x238 stride into a 4-array descriptor set at `DAT_14abbf3c4/d0/e0/416`,
  called 1,444×

The `0x1ffff` mask appears in 28,174 files corpus-wide — it is the generic
handle-index mask, too generic to be one family, but the `DAT_147c331c8`
table has exactly 10 direct accessors (a small, hot, nameable family).

## Value

1. The problem log's subsystem column is now structured for the hot tail
   (10,772 rows relabeled on first pass; `shape-bucket-labels.tsv` is the
   authority, applied via `shape_classify.py label`).
2. Patching leverage: a fix to one `gen_alloc_init` member applies to all
   6,899 structurally-identical members.
3. The handle-table family above is a concrete, small, high-call-count target
   for semantic naming.

## Limitations (logged, to solve in one batch)

- Shape normalization collapses constants, so `gen_alloc_init` mixes all
  allocation sizes. Splitting by constant *values* (not just shape) would
  sub-divide it, at the cost of bucket explosion.
- 89% of the batch is in buckets of size 1 — genuinely diverse leaf code.
  These need semantic analysis (data-ref clustering, cross-references), not
  shape matching. They remain in the problem log as `unlabeled`.
- The two giant communities in `_subsystems.json` (51,687 + 50,130) remain a
  detection artifact.
## Session 12 — top unlabeled buckets labeled (2026-12-08)

Sampled the largest unlabeled shape buckets; all confirmed homogeneous within
each bucket. Added 15 pattern labels (47 total in `shape-bucket-labels.tsv`),
relabelling **13,670** problem rows:

| bucket | members | pattern label | shape |
|---|---|---|---|
| `7a1965491cf9` | 2,295 | `gen_cond_call_wrapper2` | `f(); if (p2) g(p1,C); return p1;` |
| `1aead3414628` | 741 | `gen_state_compare_outparam` | out-param fetch, compare to `*p2`, fallback call |
| `758ab2ebeba5` | 424 | `gen_state_compare_outparam_earlyret` | same idiom, early-return form |
| `188e6ab6db8e` | 330 | `gen_ctor_release_init` | vtable set + conditional free + field zero |
| `5da06a24e549` | 301 | `gen_alloc_init_param` | alloc(size), init(ptr,p1), return ptr |
| `b1b0dc7fcb01` | 211 | `gen_field_setter8_const` | `*(byte*)(p+off)=C` |
| `2e2b24fa357d` | 166 | `gen_cond_call_wrapper1` | `f(); if (p2) g(p1); return p1;` |
| `ed442b258fd3` | 159 | `gen_flag_set_byte` | `*(byte*)(p+off) \|= C` |
| `d7a2b47bb134` | 121 | `gen_field_setter8` | `*(byte*)(p+off)=p2` |
| `74fd0456e804` | 104 | `gen_call_result_forward` | `v=f(); g(v);` |
| `b22f3087afb8` | 93 | `gen_vtable_init_vcall` | vtable set + virtual call |
| `913f2f89dab4` | 82 | `gen_flag_clear_byte` | `*(byte*)(p+off) &= 0xfe` |
| `06a3bab6a60a` | 67 | `gen_const_return` | `return C;` |
| `cef6d323c819` | 51 | `gen_field_load_guarded32` | null-guarded 32-bit field load |
| `8db6c55041c4` | 50 | `gen_call_guarded_field_arg` | call, guard, call with field arg |

### The headline find: `xmem_free` (0x140003ab0)

While sampling `7a1965491cf9` / `188e6ab6db8e` (both call `thunk_FUN_140003ab0`),
identified that function as the game's **global free/release** — the single hottest
function in the binary (**31,513 callers**). It is *not* an import thunk despite the
`thunk_` prefix. Full free-path analysis in `naming-ledger.md` § "Memory — XMem free
path". Key: the arena vtable slot 25 (+0xC8) is the "owns this pointer?" query that
drives the whole free path; it was previously unnamed.

This also explains the `gen_cond_call_wrapper2` shape: those 2,295 functions are
"conditional free wrappers" — `init(); if (flag) xmem_free(ptr, C); return ptr;`.

## Session 13 — shape classification exhausted for the remaining batch (2026-12-08)

Added 10 more pattern labels (58 total), relabelling **17,494** problem rows.
New labels: `gen_array_visitor_begin_end`, `gen_global_state_set2`,
`gen_field_null_branch_dispatch`, `gen_vtable_init_color`, `gen_field_guarded_call`,
`gen_alloc_vtable_init`, `gen_getter_guarded_pair`, `gen_alloc_init_forward`,
`gen_cond_result_select`, `gen_array_visitor_earlyret`.

Also fixed a corrupted merged line in `shape-bucket-labels.tsv` that had joined
`d25e9062d5b2` and `7a1965491cf9` labels.

### Fragmentation statistics (the exhaustion finding)

| metric | value |
|---|---|
| total distinct shape buckets | 170,608 |
| singleton buckets (1 member) | 155,263 (91.0%) |
| 2–5 members | 14,203 |
| 6–50 members | 1,060 |
| 51+ members | 82 |
| largest bucket | 117 members |

**Conclusion:** shape classification is exhausted for the remaining ~202k unlabeled
functions. 91% are singletons — genuinely unique leaf code with no structural
pattern to exploit. These functions have zero strings, zero import calls, and
unique body shapes. They cannot be named mechanically.

### What remains nameable

The 82 buckets with 51+ members are the last mechanically-nameable tier. After
the 10 new labels, the largest remaining unlabeled bucket has 117 members.
Labeling these would cover at most ~5,000 more functions — a rounding error
against the 202k total.

### Path forward for the hard batch

The remaining ~202k functions require **semantic analysis**, not structural
pattern matching. Options:
1. **Callee-based clustering** — functions calling the same set of callees are
   likely in the same subsystem. Different signal from shape.
2. **Address-range clustering** — functions in contiguous address ranges are
   likely from the same compilation unit / subsystem.
3. **Manual semantic analysis** — the user's "all logged problems will be solved
   at once" directive implies a future batch session with human guidance.

For now, these remain logged as `unlabeled` in `naming_problems.tsv`.
