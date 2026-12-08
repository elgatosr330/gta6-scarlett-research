# Full-corpus symbol naming — GTA VI (Scarlett) v1.0.2.1

Machine-generated symbol names for the decompilation of
`game_scarlett_master.exe` (image base `0x140000000`, 364,130 functions).

**DMCA posture:** these files contain addresses, sizes, inferred names and
short string *keywords* only — never decompiled source. Safe to publish as
research findings.

## Files

| file | rows | what it is |
|---|---|---|
| `names_all.tsv` | 67,914 | `entry, name, confidence, tier, evidence` — every mechanically-named function |
| `naming_problems.tsv` | 293,449 | `entry, subsystem, problem, signals` — functions the pipeline could not name; to be solved in one batch later |
| `import_thunks.tsv` | 587 | `entry, name, dll, api` — import addresses with no decompilation (thunks into the 68 imported DLLs) |

## Naming tiers (in `names_all.tsv`, column `tier`)

| tier | confidence | rule |
|---|---|---|
| `T2-thunk` | high | tiny function (≤96 B), exactly one callee, no data refs → `thunk__<subsystem>__<target>` |
| `T3-single-api` | medium | calls exactly one resolved import API → `wraps__<api>` |
| `T4-string` | medium | string-anchored → `str__<subsystem>__<fragment>` |
| `T5-hub` | low | in-degree ≥ 200 → `hub__<subsystem>__<addr>` |

Subsystem labels come from the call-graph community clustering in
`_subsystems.json` (networking, rendering, memory_xmem, audio, ui_scripting,
animation). They are *coarse* — a community label says "this function lives in
the same call-graph cluster as 50k others", not "this function does X".

## Reproducing

```
python3 tools/name_all.py scan  --corpus "$DECOMP" --imports "$DECOMP/../import_table.txt" --jobs 14
python3 tools/name_all.py name  --corpus "$DECOMP" --imports "$DECOMP/../import_table.txt" \
        --edges "$DECOMP/_edges.tsv" --subsystems "$DECOMP/_subsystems.json" --hub-deg 200
python3 tools/name_all.py report --corpus "$DECOMP"
```

## Known limitations / problem-log themes

1. **293k functions are unnamed** — they have ≥2 callees and no strings/APIs.
   These need structural analysis (call-pattern signatures), not string matching.
2. **Subsystem labels are community-level**, so `thunk__networking__...` only
   means "in the networking cluster".
3. **`wraps__memcpy` (7.7k)** — most are inlined CRT wrappers; the real
   distinction (which subsystem calls them) is in the problem log's signals.
4. Hand-verified names in `_names.tsv` (the 129-symbol naming ledger) always
   win over pipeline names; the pipeline skips any address already named there.