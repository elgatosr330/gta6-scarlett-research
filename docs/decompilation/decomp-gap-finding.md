# Finding: the decompilation is NOT 100% — ~7,836 hot functions are missing

**Date found:** 2026-12-08 (overnight naming session)
**Binary:** `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`

## What the previous handoff claimed

The handoff said `work/decomp_full/` holds "364,127 functions, 100% of `.text`",
and the driver log confirms it stopped cleanly:

```
DONE full decompile: total=364165 ok=3196 skip=360934 fail=35
=== FULL decompile driver complete ===
```

So **Ghidra's function manager** produced 364,165 functions and the driver
decompiled all of them. That part is true.

## What is actually missing

`function_entries.txt` lists **585,170** function entry points (from
call/jmp-target analysis). The call graph (`call_graph.pkl`) references
**193,687 distinct callees**, of which **174,701 have no `.c` file** in
`decomp_full/`. All 174,701 are in `func_starts`, so they are real call targets,
not random data.

Breakdown of the 174,701 missing callees by how often they are called:

| calls | count | interpretation |
|---|---|---|
| ≥100 | 652 | certainly real functions |
| 10–99 | 7,184 | almost certainly real functions |
| 3–9 | 28,693 | mostly real, some thunks |
| 1–2 | 138,172 | mostly linear-sweep false positives / stubs |

**The actionable gap is the ~7,836 functions called ≥10 times** (503,505 call
edges between them). These are hot helpers — the kind of code that matters for
frame-time and audio analysis. The 138,172 called only 1–2× are overwhelmingly
linear-sweep noise (data/jump-tables misread as entries) and are not worth
chasing.

The hottest missing callees (all confirmed to have **no** `.c` file and are
**not** in `import_table.txt`, so they are not IAT thunks):

| address | calls |
|---|---|
| `0x144d9c3b0` | 28,362 |
| `0x144d9c3c0` | 13,993 |
| `0x140004dc0` | 12,579 |
| `0x1455dbc14` | 11,019 |
| `0x144f973b0` | 9,967 |
| `0x140c88730` | 8,413 |

(`0x144d9c3b0`/`3c0` are 16 bytes apart — a thunk pair or two adjacent stubs.)

## Why Ghidra missed them

Ghidra's auto-analysis promotes call targets to functions, but it will **not**
create a function at an address that:
- falls inside an already-defined function (Ghidra treats it as code-in-function),
- it classified as data / a jump table,
- is a tail-jump stub it folded into a caller.

So these are a mix of (a) genuine functions Ghidra's analysis under-promoted and
(b) stubs/thunks folded away. The hot ones are worth forcing.

## How to fill the gap (bounded, safe)

The driver is resume-safe (skips existing `.c`). To fill the hot gap without
disturbing the current corpus:

1. Export the ≥10-call missing callees to an address list.
2. Run a Ghidra headless script that, for each address, creates a function if one
   does not exist (`createFunctionAt`) and decompiles it into a **separate**
   output dir (`work/decomp_gap/`), leaving `decomp_full/` untouched.
3. Re-run the naming pipeline over the union.

Estimated size: ~7,836 functions — a fraction of the 364K already done, so this
is a short Ghidra pass (the ~30-min analysis is paid once).

## Status / decision needed

This was found during the overnight naming session. **No Ghidra re-run has been
launched.** Filling the gap is a separate, bounded task; it is documented here so
the owner can decide whether to spend the Ghidra pass on it. The naming pipeline
currently operates on the 364,130 decompiled functions and is unaffected.