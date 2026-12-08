# Full-corpus symbol naming — GTA VI (Scarlett) v1.0.2.1

Machine-generated symbol names for the decompilation of
`game_scarlett_master.exe` (image base `0x140000000`, 364,130 functions).

**DMCA posture:** these files contain addresses, sizes, inferred names and
short string *keywords* only — never decompiled source. Safe to publish as
research findings.

## Files

| file | rows | what it is |
|---|---|---|
| `names_consolidated.tsv` | 143,996 | `entry, name, confidence, tier, evidence, source` — the authoritative named-function list (39.5% of the corpus) |
| `naming_problems.tsv` | 220,159 | `entry, subsystem, problem, signals` — every function the pipeline could **not** name; to be solved in one batch later |
| `import_thunks.tsv` | 587 | `entry, name, dll, api` — import addresses with no decompilation (thunks into the 68 imported DLLs) |
| `shape-bucket-labels.tsv` | 33 | `bucket, label` — structural pattern names for the hottest shape buckets (see `shape-classification-finding.md`) |

`names_consolidated.tsv` merges three sources with precedence
**ledger > pipeline > signature**:

| source | count | what it is |
|---|---|---|
| `ledger` | 2,856 | hand-verified names (the naming ledger) — always win |
| `pipeline` | 62,050 | mechanical rules (thunks, import wrappers, strings, hubs) |
| `family` | 42,485 | data-ref-defined generated families (T7) |
| `signature` | 36,605 | structural clusters of identical call-patterns |

> **Note (2026-12-08, `e122b95`):** a consolidation-precedence bug made the
> pipeline's placeholder names (`hub_007` …) mask the hand-curated ledger.
> Fixed with a `hand_ledger` tier (rank -1) that loads
> `docs/decompilation/naming-ledger.md`-derived `named-symbols.tsv` first and
> always wins. Named count 143,937 → 143,996; the 160 hand-verified symbols
> (e.g. `spinlock_enter_reentrant`, 13,476 callers) now surface with real
> names.
>
> **Note (2026-12-08, earlier):** the named count dropped from 124,428 to
> 116,833 after fixing the `thunk_FUN_` callee-regex bug — see
> `thunk-regex-finding.md`. The drop is a correctness improvement.

## Naming tiers (column `tier` in `names_consolidated.tsv`)

| tier | confidence | rule |
|---|---|---|
| `T2-thunk` | high | tiny function (≤96 B), exactly one callee, no data refs → `thunk__<subsystem>__<target>` |
| `T3-single-api` | medium | calls exactly one resolved import API → `wraps__<api>` |
| `T4-string` | medium | string-anchored → `str__<subsystem>__<fragment>` |
| `T5-hub` | low | in-degree ≥ 200 → `hub__<subsystem>__<addr>` |
| `T6-signature` | low | identical call-pattern group (≥3 members) → `grp__<subsystem>__<hash>__<i>` |

The `T6-signature` tier groups functions by an identical **API set** (when a
function calls ≥2 resolved imports) or an identical **callee set** / **data-ref
set** (when it calls ≤24 functions or touches ≤24 globals). Members of one group
are very likely the same logical function (per-TU copies, template
instantiations, or wrappers over one helper). The group hash in the name lets a
contributor find every sibling at once.

Subsystem labels come from the call-graph community clustering in
`_subsystems.json` (networking, rendering, memory_xmem, audio, ui_scripting,
animation). They are *coarse* — a label says "this function lives in the same
call-graph cluster as tens of thousands of others", not "this function does X".

## Reproducing

```
python3 tools/name_all.py scan         --corpus "$DECOMP" --imports "$DECOMP/../import_table.txt" --jobs 14
python3 tools/name_all.py name         --corpus "$DECOMP" --imports "$DECOMP/../import_table.txt" \
        --edges "$DECOMP/_edges.tsv" --subsystems "$DECOMP/_subsystems.json" --hub-deg 200
python3 tools/name_all.py signatures   --corpus "$DECOMP" --subsystems "$DECOMP/_subsystems.json" --min-group 3
python3 tools/name_all.py consolidate  --corpus "$DECOMP" --subsystems "$DECOMP/_subsystems.json"
python3 tools/name_all.py report       --corpus "$DECOMP"
```

## Structural shape classification (2026-12-08)

`tools/shape_classify.py` buckets the unnamed batch by normalized body shape
+ data-reference set. See `shape-classification-finding.md`. The hot tail is
highly structured (generated alloc-init constructors, field setters/getters,
vtable initializers, handle-table accessors); 89% of the batch is in
size-1 buckets of genuinely diverse leaf code that needs semantic analysis.

## Known limitations / problem-log themes

1. **220,159 functions are unnamed** — mostly leaf functions (0–1 callees) with
   no strings and no resolved imports. These are pure-computation helpers; they
   need semantic analysis (what the math does), not pattern matching. This is the
   batch to solve later.
2. **Subsystem labels are community-level**, so `thunk__networking__...` only
   means "in the networking cluster".
3. **`wraps__memcpy` (7.7k)** — most are inlined CRT wrappers; the real
   distinction (which subsystem calls them) is recoverable from the call graph.
4. Hand-verified names in the ledger always win over pipeline names.