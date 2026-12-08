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