# Arena-table accessor census + the (0,5) type-registration family

**Brief item #4 (streaming/refresh consumers) — first pass.** Census of every call site of the
arena-table accessor `FUN_144fc99c0` (`uma_arena_table_get`), and characterization of the dominant
field-5 consumer family.

All addresses are `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
Evidence: full decompile corpus (`work/decomp_full/<addr>.c`), regex census over all 1,431 caller
files. No game content reproduced here.

## 1. The accessor

`0x144fc99c0` (`uma_arena_table_get`), size 27:

```c
undefined8 FUN_144fc99c0(byte param_1, byte param_2) {
  return (&DAT_14aad45b8)[(ulonglong)param_1 * 9 + (ulonglong)param_2];
}
```

A 9-slot-per-heap table getter. **Every one of the 1,431 call sites passes heap index 0** — the
first argument is a constant 0 everywhere (4 non-literal arg forms exist, all with first arg 0).
So the effective structure is a single 9-entry table at `DAT_14aad45b8`, indexed by the second
argument ("field").

## 2. Field census (literal call sites)

| field | call sites | population character |
|---:|---:|---|
| **5** | **1,053** | uniform type-registration family (§3) — 1,009 of 1,041 functions live in the contiguous `0x145xxxxxx` code region |
| 0 | 467 | buffer free/register cluster (`0x1400xxxxx` region) — already documented in `wc-heap-consumers.md` §5 |
| 2 | 8 | rare |
| 1 | 4 | rare (the WC-arena pair users, see `wc-heap-consumers.md`) |
| 3 | 4 | rare (same pair) |
| 4, 6, 7, 8 | 1 each | singletons |

Fields 6–8 are read by exactly one function each — consistent with the `wc-heap-consumers.md`
finding that pre-sort table slots 6–8 are never written (`.bss`-zero); the single readers likely
see NULL.

## 3. The (0,5) type-registration family — template

1,041 functions call the accessor with `(0,5)`. 1,009 of them sit in the contiguous
`0x145xxxxxx` region. They share one rigid template (verified on samples `0x145540ef0`,
`0x1456a53c0`, `0x1456d7200`):

```c
id = FUN_1450cef40(map_base, map_count, HASH_CONST, default_id);  // type-id lookup
FUN_144fd9dd0(&saved, arena_slot5);        // TLS current-arena swap (save)
obj = FUN_144f97130(0x38);                 // alloc 0x38 bytes from current arena
FUN_1416cbe00(obj, count, elem_size);      // AVX2 array-fill init (variant A)
// or FUN_141895e90(obj, count, elem_size); // variant B (682 vs 686 bytes, near-identical)
DAT_xxx = obj;                              // store in a global
FUN_144fd9d80(saved);                        // TLS current-arena swap (restore)
```

Component identities (all observed):

| address | name | evidence |
|---|---|---|
| `0x1450cef40` | `type_map_lookup` | chained hash map: nodes `[hash:4][value:4][next:8]`; bucket = `hash % count`; returns `value` or the caller-supplied default. Map base/count read from `DAT_14abbeef0` (+8, +0x10) |
| `0x144fd9dd0` | `tls_arena_swap_save` | writes `param_2` into TLS slot `0x13a8`, returns the previous value via `param_1` |
| `0x144fd9d80` | `tls_arena_swap_restore` | writes the saved value back into TLS slot `0x13a8` |
| `0x144f97130` | `arena_alloc_current` | allocates from the TLS current-arena pointer (slot `0x13a8`) |
| `0x1416cbe00` | `array_fill_init_a` | AVX2 fill of `count × elem_size` into the fresh object; TLS capacity check at `+0x1450` |
| `0x141895e90` | `array_fill_init_b` | near-identical variant (686 B vs 682 B) |

## 4. One-shot, not per-frame (observed)

Indegree census over `_edges.tsv` for the 1,041 population members: **937 have indegree exactly
1**, 54 have 0, 38 have 2, 12 have ≥3. A per-frame pool consumer would show high or uniform
indegree; indegree-1 is the signature of one-shot registration called from a single init site.

**Conclusion:** the field-5 arena is an **init-time typed-array registry** — each family function
registers one typed array (resolved by a hashed type key) into the shared arena and stashes the
object in a global. This is consistent with the earlier finding (`streaming-refresh-consumers.md`)
that allocation happens once at init: the per-frame traffic leonida measures is in the *contents*
of these long-lived arrays, written by statically-opaque update code, not in allocation churn.

## 5. The type-key constants — RESOLVED: the type map is dead code

The family passes 135 distinct 32-bit constants as the hash key to `type_map_lookup`
(e.g. `0xf0acc312`, `0x8586fcae`). **None resolve against the RPF9 dictionary**
(`tools/decode_hash.py`, 1,016,449 entries) except one (`0x74b31be3` = `vehicles`).

**Resolution (2026-12-08):** the type map at `DAT_14abbeef0` is a chained hash **set**, not a
map, and it is **semantically dead**:

1. The only insert function is `0x141d6fdc0` (`type_set_insert`). It hardcodes every node's
   value to `0xffffffff` (`puVar5[1] = 0xffffffff`). It has exactly **2 call sites**, both
   passing `DAT_14abbeef0`: `0x145adb410` inserts `0x9f0123e3`, `0x145b56330` inserts
   `0x4dc9332c`. Neither inserted key is ever looked up.
2. `type_map_lookup` (`0x1450cef40`) returns `param_4` (the caller-supplied default) when the
   key is found with value `0xffffffff`, AND when the key is not found, AND when count == 0.
   Since every node's value is `0xffffffff`, the lookup **always returns its 4th argument**.
3. The map wrapper object (0x28 bytes at `DAT_14abbeef0`) is created by the master init
   `0x142240da0`; its bucket array (+8) and count (+0x10) are zeroed by the constructor
   `0x145c8ff30` and lazily initialised by `0x141922710` (`type_set_init`) on first insert.
   No code anywhere in the 364,127-function corpus writes the bucket array or count except
   the insert/init pair.

**Consequence:** the 135 type-key constants are vestigial — they have zero runtime effect. The
field-5 family template's step 1 (`type_map_lookup`) is a no-op that returns a constant. The
batch-naming idea ("name 1,009 functions by their type key") is **dead** — the keys carry no
semantic information. Family functions must be named by other signals (data-ref clustering,
string refs, call-graph position).

This is consistent with a disabled feature: the type-set mechanism was likely a debug/telemetry
type-registration system compiled into the retail build but never populated (only 2 keys
inserted, never queried).

Remaining open item (still useful, independent of the dead map):
1. Determine which family functions' arrays are written per frame (the refresh-volume source):
   cross-reference the stored globals (`DAT_1478ac030`, `DAT_1492e3318`, …) against leonida's
   watched-range log.

**Confidence:** §1–§3 = high (direct code reads, rigid template). §4 = high (indegree census).
§5 = high (exhaustive corpus search: zero writers to bucket array/count outside the insert pair).