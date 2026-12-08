# Finding: profile of the 239,702 unnamed functions

**Date:** 2026-12-08 · **Source:** join of `naming_problems.tsv` × `_scan.tsv`

The naming pipeline names 124,428 functions (34.2%) and logs 239,702 as unnamed.
This profiles *what the unnamed batch actually is*, so the "solve all logged
problems at once" pass is aimed correctly.

## Signal profile of the 239,702 unnamed functions

| has API | has string | has callees | has data refs | count | interpretation |
|---|---|---|---|---|---|
| – | – | ✓ | ✓ | 108,529 | information-rich internal helpers, but **unique** call patterns |
| – | – | ✓ | – | 73,058 | call other functions, touch no globals |
| – | – | – | – | 43,683 | fully isolated leaves (see below) |
| – | – | – | ✓ | 14,056 | touch globals only |
| ✓ | – | * | * | 373 | tiny remainder (already mostly captured by T3) |

## Key conclusions

1. **The unnamed batch is real code, not linear-sweep garbage.** Sampling the
   43,683 "fully isolated" functions shows genuine leaf logic: bounded loops over
   refcounted arrays, `LOCK()`/`UNLOCK()` critical sections, pointer-chasing
   setters. Median size 44 bytes. They are small leaf helpers, not data
   misread as code.

2. **They call `thunk_FUN_*` stubs.** The isolated functions call thunks whose
   targets *do* exist in the corpus (e.g. `140003ab0`, `144e3f360`,
   `14068adf0` all have `.c` files). There are **13,807 distinct thunk targets**
   referenced corpus-wide. The scan reports `n_callees=0` for these because the
   callee regex is `\bFUN_([0-9a-fA-F]{6,})\b`: the leading `\b` requires a
   non-word character before `FUN_`, but in `thunk_FUN_…` the preceding `_` is a
   word character, so the boundary fails and the call is never matched. Verified
   directly: the regex matches `FUN_144e3f360` but not `thunk_FUN_140003ab0`.
   This is a measurement gap in the scan, not an absence of calls — the "fully
   isolated" bucket is therefore *understated* as isolated.

3. **The 108,529 callee+data functions are the hard core.** They have the most
   structure but unique call patterns, so signature clustering (which groups by
   *identical* callee/data sets) cannot name them. Naming them requires semantic
   analysis (reading the math) or propagation from a labeled neighborhood — this
   is the batch to solve in the dedicated pass.

4. **The subsystem labels are coarse and one is misleading.** The `networking`
   community holds 115,343 members spanning the *entire* address range
   (0x140001000–0x145f363e0). That is a community-detection failure (the largest
   component absorbed everything), not a real subsystem. Any name stamped
   `networking` by the pipeline is therefore unreliable. Fixing the clustering is
   a prerequisite for trustworthy subsystem-scoped names.

## What this means for the naming effort

- Mechanical pattern matching is **exhausted** for the current signal set: the
  remaining 239,702 are dominated by unique-pattern leaf functions.
- The next real gains come from (a) semantic analysis of the 108,529 callee+data
  functions, (b) fixing the subsystem clustering so labels are trustworthy, and
  (c) the RPF9 hashed-name decoder for runtime lookups (the 809 immediate-hash
  functions found by `hash_ref_scan.py` are the static tip of that iceberg).
- Per the user directive, these are logged as problems to be solved in one batch.