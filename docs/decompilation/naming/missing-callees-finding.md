# Finding: the "7,836 hot missing callees" were a stale-pickle artifact — the corpus is complete

**Date:** 2026-12-08 · **Status:** resolved · **Affects:** `missing_callees_hot.tsv`, `call_graph.pkl`

## The question

The handoff listed as its #1 next step: *"Investigate the 7,836 hot missing
callees. Determine if they are real functions that Ghidra missed, or false
positives."* The claim was that the call graph referenced 174,701 callees with
no `.c` file, of which 7,836 were "hot" (≥10 calls, 503K total edges), and the
hottest (`0x144d9c3b0`, 28,362 calls) looked like a real function Ghidra had
failed to promote.

## The answer: they are false positives — mid-function addresses

Three independent checks, all agreeing:

### 1. The PE's own function table (`.pdata`) says they are not functions

`.pdata` is the x64 OS's authoritative function-boundary table (every function
needs an entry for stack unwinding). It holds **299,257** function entries.

- **7,440 of the 7,836** hot addresses fall *inside* a `.pdata` function range
  — they are mid-function addresses, not entry points.
- **0 of 7,836** are a `.pdata` function *start*.

Example: `0x144d9c3b0` (the "28,362-call" function) sits at offset **+0x1c0**
inside the function `0x144d9c1f0–0x144d9c45f`. `0x144d9c3c0` (+0x1d0) and
`0x144d9c3e0` (+0x1f0) are in the *same* function. The "16-byte spacing"
pattern that looked like a stub table is just consecutive instructions inside
one function body.

### 2. The current corpus does not reference them at all

`grep -rl 'FUN_144d9c3b0'` over all 364,130 `.c` files → **0 hits**. The
current corpus correctly references the *containing* function instead
(`FUN_144d9c1f0` → 2 files, `FUN_140004ce0` → 10 files). Ghidra normalizes
call targets to function entry points, so mid-function addresses never appear
as `FUN_` labels in decompiled output.

### 3. The real missing-callee count from the current corpus is 7

Scanning the current `_scan.tsv` callee column: **81,741 distinct callee
addresses**, of which only **7 have no `.c` file** — **24 edges, 0.01%** of
229,520 total callee edges. All 7 are confirmed `.pdata` function starts at
offset +0x0, and all 7 appear as `FAIL` lines in `_report.txt` (Ghidra's
decompiler threw on them). They are real functions, but a negligible number.

## Why the discrepancy existed

`call_graph.pkl` is dated **Dec 4 16:50**; the `.c` corpus is dated **Dec 5**.
The pickle was built from an earlier corpus/analysis state (its `func_starts`
count of 585,170 matches neither Ghidra's function manager — 364,162 — nor
`.pdata` — 299,257, indicating it came from a linear-sweep or pre-normalization
source). `missing_callees_hot.tsv` was derived from that stale pickle. The
current corpus, scanned after the `thunk_FUN_` regex fix, is correct.

## Conclusions

1. **There is no decompilation gap to fill.** The corpus (364,130 `.c` files)
   matches Ghidra's function manager (364,162 functions, 35 decompile failures).
   The "174,701 missing callees / 7,836 hot" figure was an artifact.
2. **`call_graph.pkl` is stale and should not be trusted** for function-start
   counts or missing-callee analysis. The authoritative edge list is
   `_edges.tsv` (built by `decomp_analyze.py index` from the current corpus,
   filtered to intra-corpus edges).
3. **The 7 genuinely-missing functions** are real but tiny in number; they
   can be re-decompiled individually if desired (they are the
   decompiler-failure cases). All 7 verified as `.pdata` function starts:

   | address | call_count | size (from `_report.txt`) |
   |---|---|---|
   | `0x1408a9d80` | 14 | 456 |
   | `0x140aca500` | 4 | 1088 |
   | `0x14193d3d0` | 1 | 1899 |
   | `0x141995f70` | 2 | 681 |
   | `0x141f45850` | 1 | 129632 |
   | `0x14221cfb0` | 1 | 89 |
   | `0x143be78d0` | 1 | 63078 |

   Total: 24 edges = 0.01% of 229,520 callee edges.

## Action taken

- `missing_callees_hot.tsv` replaced with the corrected 7-entry list from the
  current corpus.
- This finding documented; the stale pickle left in place but marked untrusted.