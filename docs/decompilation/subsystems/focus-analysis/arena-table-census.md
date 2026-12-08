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

## 5. The 38 type-key constants — open item

The family passes 38 distinct 32-bit constants as the hash key to `type_map_lookup`
(e.g. `0xf0acc312`, `0x8586fcae`). **None resolve against the RPF9 dictionary**
(`tools/decode_hash.py`, 1,016,449 entries) — so this is a different key space than the archive
name hashes: either internal type IDs, or hashes of names absent from the community list, or a
different hash function.

Open items:
1. Find where the type map at `DAT_14abbeef0` is **built** (writers of that global: `0x14003afa0`,
   `0x140040610`, `0x1400bf970`, `0x14077cdc0`, `0x140962df0`, `0x140cb65c0`, `0x140cba630`,
   `0x140da61b0`, …). The builder's input table would name the 38 type keys.
2. Once keys are named, each family function can be mechanically named
   `<type_key>__array_init` — a 1,009-function batch naming pass.
3. Determine which family functions' arrays are written per frame (the refresh-volume source):
   cross-reference the stored globals (`DAT_1478ac030`, `DAT_1492e3318`, …) against leonida's
   watched-range log.

**Confidence:** §1–§3 = high (direct code reads, rigid template). §4 = high (indegree census).
§5 = open.