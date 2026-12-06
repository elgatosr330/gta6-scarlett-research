# Subsystem Map — Methodology

This directory is an **automatically generated, DMCA-safe map** of the game's
decompiled logic, organized into functional modules (subsystems). It contains
**addresses, sizes, call-graph degrees and inferred names only — no decompiled
source code, no assets, no keys.**

## What it is

The full binary resolves to ~585k functions. Individually naming them all is not
how reverse engineering works at this scale; what *is* tractable and useful is a
**subsystem map**: which functions belong together (rendering, audio, UI/scripting,
memory/UMA, networking, physics, animation, input) and where the high-value "hub"
functions sit inside each.

## How it is generated

Pipeline: `tools/decomp_analyze.py` (pure Python + networkx). Four phases over a
corpus of one-`.c`-per-function files produced by the Ghidra decompile scripts:

1. **index** — parse every `.c` file → entrypoint, size, caller count, referenced
   `FUN_*` callees, `DAT_*` data refs, string literals, and named API imports
   (XMem*/D3D12*/Win32). Emits `_index.tsv`, `_index.json`, the corpus-derived
   call edge list `_edges.tsv`, and per-function data refs `_data.tsv`.
2. **cluster** — build a graph over the live function set from two edge sources:
   - **call edges** (function A references `FUN_B`), and
   - **rare-global co-reference** (A and B both touch an uncommon `DAT_*`).

   Run Louvain community detection → functional modules. Each module is labeled by
   scoring its *aggregate* string/API signal against subsystem keyword sets, so a
   module of 300 rendering functions labels as `rendering` even when most members
   carry no strings individually.
3. **name** — suggest names where confidence is high: import wrappers → after the
   API; tiny single-call thunks → `thunk_*`; string-anchored functions →
   `<module>_<slugified-string>` (e.g. `rendering_sr_denoising`,
   `rendering_water_micro_geom_renderer`); top hubs → `hub_NNN`.
4. **docs** — render one markdown per module (top-N by size) + a README index.

## Reproduce

```bash
python3 tools/decomp_analyze.py index   --corpus <corpus_dir>
python3 tools/decomp_analyze.py cluster --corpus <corpus_dir>
python3 tools/decomp_analyze.py name    --corpus <corpus_dir>
python3 tools/decomp_analyze.py docs    --corpus <corpus_dir> --out docs/decompilation/subsystems
```

## Status: FULL CORPUS

The map currently in this folder was generated from the **viable+called function
sample (~14.8k functions)** — the subset that is both called and substantial. It is
a first cut that proves the pipeline and surfaces the major subsystems (rendering,
audio, memory/XMem, UI/scripting, networking, input).

It will be **regenerated from the full ~585k-function corpus** once the complete
decompile finishes; at that point every callee is present, the call graph becomes
dense, and the currently-"unlabeled" modules resolve into real subsystems. The
`unlabeled` entries here are an artifact of the sparse sample, not a finding.

## Confidence

Names are **inferred**, not verified. A `rendering_*` name means "this function's
module is dominated by rendering strings and it references this particular literal" —
it is a strong hint for triage, not proof of behavior. Verify against disassembly
before relying on any single name.
