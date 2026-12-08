# Decompiling `game_scarlett_master.exe` — status & organized picture

**What this is.** A full decompile of the leaked Xbox Series (Scarlett) title
binary, and the running "organized picture" of what each part of it does. This
folder is the entry point for all of that work; start here, then follow the
links down.

> **Runtime-agnostic.** Everything in this folder is about the **game binary**,
> not about which runtime runs it. It was produced under mandy/leonida and stays
> true after the switch to **larp (LarpCity / CNF)** on 2026-12-07 — see
> [../BASELINE.md](../BASELINE.md). The findings below describe `game_scarlett_master.exe`
> itself, so they do not change when the runtime does.

## What was decompiled & how

| | |
|---|---|
| target | `game_scarlett_master.exe`, v1.0.2.1 |
| image base / entry | `0x140000000` / `0x1456A1EC8` |
| size | 120 MB exe, `.text` 95.2 MB |
| tool | Ghidra 12.1.4 (headless), full C decompile of **all** functions |
| coverage | **364,127 functions — 100% of `.text`** |
| corpus | local-only `GTA 6 Decompilation/work/decomp_full/<addr>.c` (+ `_index.tsv`, `_edges.tsv`, `_data.tsv`). **Not committed** — DMCA guardrail: the repo carries addresses, names, sizes and roles only, never decompiled C source. |

The binary is **symbol-free**: functions are named by address, and there are no
subsystem strings in `.rdata` (zero hits for `shadow`, `lighting`, `decal`,
`texture`). So the decompile answers *"what does the code at address X do"*, not
*"where is feature Y"* — that gap is now bridged by [feature-index.md](feature-index.md),
which joins larp's 86 hand-written replacement `.hlsl` headers to the title's
string-named feature registry. See [navigability.md](navigability.md) for what
that means in practice.

## The organized picture (one paragraph)

The title is a conventional RAGE-style engine with a console unified-memory
(UMA/XMem) core. Its memory arenas are allocated **once at init** and never
re-allocated per frame; the per-frame traffic is in the *contents* of long-lived
buffers, not in allocation churn. Audio is **fire-and-forget on a dedicated
self-paced APU thread**, and there is **no software mixer** anywhere (zero
`IAudioRenderClient`/`XAudio`/`waveOut` call sites across all 364k functions) —
output goes exclusively through the console APU hardware queue. Cutscenes are a
"movie" subsystem that resolves Bink video from named resources with a **"faux"
fallback** when the real asset is absent (the likely reason intro *audio* plays
but *video* is black on a port). The renderer is a **string-named feature
registry**: 146 passes/effects looked up by name through one function. The frame
loop is a clean `enter → construct → update → present → exit` bracket with a
throttle governor, and the low-level locks are a **custom reentrant user-mode
spinlock**, not Win32 `CRITICAL_SECTION`.

**How this connects to the runtime work.** Under mandy/leonida these findings
proved the per-frame cost was *runtime-side* page-tracking (the title's memory is
one-shot, so ~5 GB/frame of watched traffic had no game-binary cause) — that line
of investigation retired with the runtime switch. Under **larp/CNF** (now 94%
GPU-bound, a healthy state) the same decompile feeds the *forward* work: larp's
heap-event hooks are verified byte-for-byte against these functions
([../research/heapfeed-hook-verification.md](../research/heapfeed-hook-verification.md)),
and its replacement shaders are cross-referenced to the addresses below.

## Where to look (navigation)

**Start here for "what is address X":**

| doc | what it gives you |
|---|---|
| [naming-ledger.md](naming-ledger.md) | **the flat index** — every resolved function & global (129 symbols: 111 fns + 18 globals), grouped by all 13 subsystems, each with a one-line purpose and `observed`/`inferred` confidence. The single source of truth for names. |
| [named-symbols.tsv](named-symbols.tsv) | the same registry as **machine-readable TSV** (address, name, kind, subsystem, purpose, confidence) — for tooling, joins against your own decompile, and Ghidra import. Regenerate after ledger edits: `python3 tools/ledger_to_tsv.py`. |
| [feature-index.md](feature-index.md) | **"where is feature Y"** — joins larp's 86 replacement-shader headers (program names, prose, table offsets) to the title's string-named feature registry (209 features across two lookup functions), with per-feature addresses. Token-overlap join, marked `inferred`; machine-readable: `feature-index-larp.tsv` + `feature-index-title.tsv`. Regenerate: `python3 tools/feature_index.py`. |
| [tools/ghidra_apply_names.py](../../tools/ghidra_apply_names.py) | GhidraScript that **applies the registry to your own decompile** — renames `FUN_*`, creates missing functions, labels globals; never clobbers names you already set. |
| [navigability.md](navigability.md) | what the decompile **can and cannot** answer; when to use it vs larp's replacement sources. |

**Priority-area deep dives** (mechanism, call graphs, evidence) — in
[`subsystems/focus-analysis/`](subsystems/focus-analysis/):

| doc | area |
|---|---|
| [subsystem-map.md](subsystems/focus-analysis/subsystem-map.md) | **full-game map of all 13 subsystems** + the cross-cutting load-bearing hubs (the ranked census). |
| [memory-xmem.md](subsystems/focus-analysis/memory-xmem.md) | the unified-memory layer and how it maps to the discrete-GPU copy problem. |
| [xmem-flag-decode.md](subsystems/focus-analysis/xmem-flag-decode.md) | every `XMemVirtualAlloc` flag word decoded; proves exactly 3 write-combined allocations. |
| [wc-heap-consumers.md](subsystems/focus-analysis/wc-heap-consumers.md) | the single WC streaming heap, chased to its arena ctor + consumers. |
| [paged-arena-vtable.md](subsystems/focus-analysis/paged-arena-vtable.md) | resolves the paged/WC-arena vtable; which slot allocates vs guards. |
| [streaming-refresh-consumers.md](subsystems/focus-analysis/streaming-refresh-consumers.md) | the general-heap allocation chain — proves one-shot init, not per-frame churn. |
| [audio-thread.md](subsystems/focus-analysis/audio-thread.md) / [wasapi-mixer.md](subsystems/focus-analysis/wasapi-mixer.md) | the APU pump thread; and the **negative result** (no software mixer). |
| [rendering.md](subsystems/focus-analysis/rendering.md) | 146 registered render features + meshlet / tiled-lighting / RT / culling hubs. |
| [cutscene.md](subsystems/focus-analysis/cutscene.md) | the "movie" subsystem, Bink resolution, and the faux fallback. |
| [fps-pacing.md](subsystems/focus-analysis/fps-pacing.md) / [hot-path.md](subsystems/focus-analysis/hot-path.md) | frame lifecycle + throttle governor; the per-frame CPU core (16 batches). |

**Auto-generated module map** — [`subsystems/`](subsystems/) `mod000X_*.md`
(Louvain clustering of the call graph, 32 modules) + [METHODOLOGY.md](subsystems/METHODOLOGY.md).
Coarser than the focus docs; useful for structure without names.

**Earlier (Dec 2–4) analysis** — top-level `docs/decompilation/`:
`01-xmem-architecture`, `02-rendering-pipeline`, `binary-structure`,
`cross-reference`, `device-vmem-initialization`, `function-analysis`,
`mainloop-bink-cutscene-structure`, `memory-system`, `texture-streaming-analysis`,
`top200-indegree-function-inventory`, `uma-memory-manager`, `xmem-flag-analysis`.

## Key resolved findings (the "organized picture" in bullets)

- **Audio is a dedicated, self-paced APU thread** — chain
  `audio_thread_main → {sleep_wrapper | job_worker} → audio_system_tick →
  apu_process_frame → apu_pump_queues → apu_submit_pending_queue`. Slot pool =
  128; `0x3c0` frames = 960 = 20 ms @ 48 kHz. Fire-and-forget, not frame-paced.
- **No software mixer exists** (full-corpus census: 0 call sites). Audio output is
  exclusively the APU hardware queue — so an audio stall is an APU-slot /
  audio-thread / host-output problem, not a game-mixer fix.
- **Memory arenas are one-shot at init.** The `(0,5)` general heap and the single
  write-combined streaming arena are allocated once; per-frame cost is in buffer
  *contents*, written by statically-opaque update code — not allocation churn.
- **Cutscene "faux" fallback** explains black-video / audio-plays: `movie_resource_loader`
  logs `… requires faux` when the real Bink asset is absent and substitutes a stand-in.
- **Renderer = string-named feature registry**: 146 passes/effects through one
  lookup function; meshlet/tiled-lighting/RT/cascade-shadow hubs identified by address.
- **Custom reentrant user-mode spinlock** (owner-thread-id in high 32 bits +
  recursion count), not Win32 `CRITICAL_SECTION` — matters for any lock-related patch.

## What's open / parked

- **Per-function naming is a long tail.** 129 symbols (111 functions) of 364,127
  are named at the *hub* level (all 13 subsystems covered). Deeper per-function naming has
  diminishing returns for the FPS goal; the ledger grows as specific addresses
  come up from logs/crashes/hooks.
- **Feature→address mapping** was indirect because the binary is symbol-free; it is
  now built as [feature-index.md](feature-index.md) (larp HLSL headers × title string
  registry → addresses, `inferred` join). The decompile remains the right tool for
  tracing a *specific* address already identified from a log, crash, or hooked call site.
- **TTPF pixel decoding** is tracked separately under
  [../formats/ttpf-spec.md](../formats/ttpf-spec.md) (spec merged; pixels still open).

## Guardrails

Everything here stays DMCA-safe: addresses, names, sizes, flag/constant words and
API/import names only — **no decompiled C source, no game content, no binaries**.
The local corpus (`GTA 6 Decompilation/work/decomp_full/`) is never committed.
Mark every new row `observed` (read from bytes) vs `inferred` (role from context).
