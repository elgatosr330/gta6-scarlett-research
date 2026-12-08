# Dirty-page tracker (the game's own write-tracking over its XMem region)

Status: **observed** unless marked *inferred*. Found 2026-12-08 via data-ref
clustering (`tools/data_ref_clusters.py`): the triple
`DAT_14abce178, DAT_14abce1e8, DAT_14abce1f8` is referenced by 2,565 / 2,554 /
2,547 functions respectively, and 2,136 functions reference exactly that triple.

## Why this matters for the project

This is the **game's own page-granular dirty tracker over its committed XMem
(unified-memory) region**. It is the *source* of the per-frame page-refresh work
that the leonida translation layer then pays for: leonida's write-tracking /
shadow-compare layer reacts to the game marking pages dirty. Owner logs show
~4.4 GB checked per frame with ~99.6% unchanged — i.e. the translation layer is
re-validating pages the game itself already knows are dirty.

For the discrete-GPU+RAM goal this is the key hook: the game already maintains a
bitmap of which 512-byte pages of its UMA region were written. Anything that
suppresses or coalesces those marks (game-side patch, or translation-layer
policy) removes the refresh cost directly. This corroborates the earlier finding
that the XMem arenas are built once at startup and never touched per-frame —
the per-frame cost is the *tracking*, not the arena mutation.

## The global block (0x14abce178 .. 0x14abce1f8)

| global | role | evidence |
|---|---|---|
| `DAT_14abce178` | base of the tracked region; written only by the region registrar `0x145b53d90` (from the return of `FUN_141d6e620`, the XMem virtual-memory configure fn) and zeroed by teardowns `0x143e1a850` / `0x145efdf40` | observed (3 writers, all read) |
| `DAT_14abce180` | page count: `(region_size - 0x200000) >> 0x10` (64 KB units) | observed (`0x145b53d90`) |
| `DAT_14abce188/190/198/1a0` | descriptor words copied from `_DAT_146178f40` / `_UNK_146178f48` | observed (`0x145b53d90`) |
| `DAT_14abce1a8` | spare size in 64 KB units (`param_2 >> 0x10`) | observed (`0x145b53d90`) |
| `DAT_14abce1b0` | committed size (`param_1 - param_2`) | observed (`0x145b53d90`) |
| `DAT_14abce1b8` | byte bitmap, `_Size+1` bytes, memset 0, last byte `0xff` | observed (`0x145b53d90`) |
| `DAT_14abce1c0` | cleared by region teardown `0x143e1a850` after `FUN_143e1a8b0(base, spare)` | observed |
| `DAT_14abce1e8` | base of the 16 MB tracked region; set by tracker init `0x141d6e5c0` | observed |
| `DAT_14abce1f0` / `DAT_14abce1f4` | counters; init requires both `< 0x8000`, sets `f4 = 0x8000`; teardown zeroes both | observed |
| `DAT_14abce1f8` | **dirty bitmap**: `0x8000` bytes = 32,768 bits × 512-byte pages = 16 MB region | observed (memset size in init) |

## Key functions

| address | name | role | confidence |
|---|---|---|---|
| `0x145b53d90` | `dirty_region_register` | calls `FUN_141d6e620` (XMem virtual-memory configure) with (base, spare), stores the committed base in `DAT_14abce178`, computes page counts, allocates the byte bitmap | observed |
| `0x145b53ba0` | `dirty_tracker_subsystem_init` | calls the registrar, then tracker init `0x141d6e5c0`, then initialises the `_DAT_1498c1xxx` descriptor table and two function pointers (`DAT_1498c1d88/d90`) | observed |
| `0x141d6e5c0` | `dirty_page_tracker_init` | sets `DAT_14abce1f4 = 0x8000`, `memset(DAT_14abce1f8, 0, 0x8000)`, `DAT_14abce1e8 = base` | observed |
| `0x143dddee0` / `0x143e0a9c0` | `dirty_page_tracker_shutdown` (twins) | zero the counters, free the bitmap via `thunk_FUN_140003ab0` | observed |
| `0x143e1a850` | `dirty_region_unregister` | `FUN_143e1a8b0(base, spare)`, zero `DAT_14abce1c0/178/198`, free `DAT_14abce1b8` | observed |
| `0x145efdf40` | `dirty_tracker_globals_reset` | zeroes the block, sets defaults (`DAT_14abce1e4 = 1000`) | observed |
| `0x1401c2850`, `0x1401c3050`, … | `dirty_bitmap_flush_*` | large functions (1,062 / 1,158 B) that iterate the per-object bitmap (`*(uint*)(obj+0x18) + (i>>5)*4 >> (i&31) & 1`) and process dirty entries | inferred (2 samples) |

## The 2,136-member note-write family

Every member has the same core idiom (sampled; 879 distinct normalised shapes —
these are per-subsystem copies of one inlined helper, not identical functions):

```c
if (ptr >= DAT_14abce178 && ptr <= DAT_14abce178 + 0x1fffff)   // 2 MB quick guard
  if (ptr >= DAT_14abce1e8 && ptr < DAT_14abce1e8 + 0x1000000) // 16 MB tracked region
    DAT_14abce1f8[(ptr - DAT_14abce1e8) >> 9] = 1;               // 512-byte page dirty bit
```

The pipeline had labelled these `dref__14abce178,14abce1e8,14abce1f8__fam__NNNN`
(low-confidence placeholders). They are now labelled `dirty_page_track_note__NNNN`
via the curated `docs/decompilation/naming/family-labels.tsv`.

## Open questions (logged, not blocking)

1. What is the 2 MB quick-guard window at `DAT_14abce178`? If `14abce178 ==
   14abce1e8` after init, the guard is a redundant fast path; if `14abce178` is
   re-based at runtime, it is a live sub-region pointer. *Unresolved.*
2. Who consumes the dirty bitmap (the flush functions)? Which subsystem reads
   `DAT_14abce1f8` and acts on set bits? *Unresolved — next session.*
3. The `_DAT_1498c1xxx` descriptor table initialised by `0x145b53ba0`
   (values 0x41/8/0x81/0x10/0xc1/0x18/0x101/0x20/5/9/0x30028) — resource-type
   registry? *Unresolved.*