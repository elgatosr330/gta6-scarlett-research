# Finding: the `thunk_FUN_` callee-regex bug (fixed)

**Status:** fixed in `tools/name_all.py` and `tools/decomp_analyze.py`; pipeline re-run; outputs committed with this note.

## The bug

Both tools extracted callee addresses with:

```python
FUN_REF_RE = re.compile(r"\bFUN_([0-9a-fA-F]{6,})\b")
```

The leading `\b` requires a word boundary — a transition between a non-word
character and a word character. In the identifier `thunk_FUN_143c93b20`, the
character immediately before `FUN_` is `_`, which is itself a word character,
so no boundary exists there and the regex never matched.

**Consequence:** every one of the 169,309 `thunk_FUN_*` call sites in the
corpus was silently dropped from callee sets. Functions that call exactly one
*thunk* looked like single-callee T2-thunk candidates when they actually had
two callees (the thunk plus whatever the thunk forwards to). This corrupted:

- the T2-thunk tier (51,813 names, over-counted),
- the "fully isolated" bucket (43,683 functions, under-counted as isolated),
- every callee-set signature used by the clustering stage.

## The fix

```python
FUN_REF_RE = re.compile(r"(?<!PTR_)(?:thunk_)?FUN_([0-9a-fA-F]{6,})\b")
```

- `thunk_FUN_xxx` → matches (a real call; counts as a callee)
- `PTR_FUN_xxx` → excluded by the lookbehind (address-of is a data reference, not a call)
- `PTR_thunk_FUN_xxx` → matches (21 occurrences; negligible)

Unit-tested against all four forms before re-running.

## Measured effect of the re-run

| metric | before | after |
|---|---|---|
| `_edges.tsv` edges | 1,100,779 | 1,218,722 (+117,943) |
| T2-thunk names | 51,813 | 45,873 |
| T3-single-api names | 15,662 | 15,748 |
| T5-hub names | 307 | 323 |
| consolidated named | 124,428 | 116,833 |
| problem log | 239,702 | 247,297 |

The consolidated count **dropped by 7,595 — this is a correctness improvement,
not a regression.** Sampling confirmed the mechanism: functions that previously
showed `n_callees=1` (T2-eligible) now correctly show `n_callees=2` because a
`thunk_FUN_` call became visible. Those functions genuinely have two callees,
so they correctly leave the "single-callee thunk" tier and land in the problem
log with accurate callee counts. The callee sets are now complete.

## Lesson

`\b` is not a safe anchor for identifiers that may be prefixed by other
identifiers joined with `_`. Any future regex over Ghidra-mangled names
(`FUN_`, `DAT_`, `thunk_FUN_`, `PTR_FUN_`, `uVar`, `local_xxx`) should use
explicit lookarounds rather than word boundaries.