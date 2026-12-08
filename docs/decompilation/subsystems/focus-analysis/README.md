# Focus-Subsystem Analysis (audio / cutscenes / rendering / memory / FPS)

This folder is the **per-function analysis** of the five priority subsystems, produced by a
full-corpus scan of all 364,127 decompiled functions. It complements the auto-generated
`../mod*.md` module map (Louvain clustering) with a *signal-anchored* view: every function is
scored against each priority area using API-identifier hits (strong) and string-literal keyword
hits (weak), then ranked by score + call-graph degree.

## Method (`tools/focus_scan.py`, local-only)

Single pass over `work/decomp_full/*.c`. For each function it records:

- **size** — from the decompile header
- **out-degree / in-degree** — count of `FUN_<hex>` references it makes / is made by (call graph)
- **area score** — `3 × (# strong API hits)` + `(# keyword literal hits, capped)` per area

Strong anchors are case-sensitive SDK identifiers (`XMem*`, `ID3D12*`/`D3D12*`/`DXGI*`,
`XAudio2*`). Weak anchors are case-insensitive substrings inside string literals (e.g. `"tiled_lighting"`,
`"water_pool"`, `"audioframetimer"`). Output: `work/focus/focus_all.tsv` (local only — **not** pushed,
per the DMCA guardrail that derived indexes stay local; only these distilled docs are published).

> **Reading note.** String-literal anchoring finds the *naming / config surface* of a subsystem
> (feature flags, asset paths, log strings, settings keys) very well. It does **not** find hot inner
> loops that carry no literals (e.g. the audio mix loop, the per-tile lighting shader dispatch). Those
> are located by call-graph degree instead — see each doc's "hubs" section.

## Area coverage (functions scoring > 0)

| Area | fns scored | What the anchor layer captures |
|------|-----------:|-------------------------------|
| rendering | 150 | feature registry, draw-target names, D3D12/RT entry points |
| memory (XMem/UMA) | 82 | the complete `XMem*` API surface + telemetry |
| fps / pacing | 52 | frame lifecycle, present, throttling, framebuffer count |
| audio | 43 | sound-type dispatch, loudness curves, driver/DSP settings |
| cutscene ("movie") | 16 | movie resource loader, moviedef/data/view, intro |

## Files

> **Naming registry:** every resolved function/global is consolidated in the flat index at
> [`../naming-ledger.md`](../naming-ledger.md) — the single source of truth for "what each address is."

- [subsystem-map.md](subsystem-map.md) — **full-game map of all 13 subsystems** (the five above plus networking, ui_scripting, animation, physics, ai_gameplay, vehicles, weapons, world_streaming) + the cross-cutting load-bearing hubs.
- [memory-xmem.md](memory-xmem.md) — **mission-critical**: the full unified-memory layer and how it maps to the discrete-GPU copy problem.
- [xmem-flag-decode.md](xmem-flag-decode.md) — decodes every `XMemVirtualAlloc` flag word; proves there are exactly **3 write-combined allocations** and classifies all ~25 sites by leonida's watch predicate (the static half of Tier-1 #2).
- [wc-heap-consumers.md](wc-heap-consumers.md) — the single WC heap, chased forward to its arena ctor and consumers.
- [paged-arena-vtable.md](paged-arena-vtable.md) — resolves the paged/WC-arena vtable `0x1461883a0`: slot `+0x30` is a cheap `int3` state-guard (not an allocator), slot `+0x00` is the real alloc; unblocks slot-targeted patching and confirms the arena path is not the per-frame cost.
- [streaming-refresh-consumers.md](streaming-refresh-consumers.md) — the `(0,5)` general-heap allocation chain; proves it is one-shot init, not per-frame churn.
- [handle-state-table.md](handle-state-table.md) — the complete 10-accessor family of the per-handle 2-bit state table `DAT_147c331c8` (object-lifecycle tracking); named by data-ref census.
- [audio-thread.md](audio-thread.md) / [wasapi-mixer.md](wasapi-mixer.md) — the APU pump thread and the WASAPI mixer pacing question.
- [rendering.md](rendering.md) — 146 registered render features + meshlet / tiled-lighting / RT / culling hubs.
- [audio.md](audio.md)
- [cutscene.md](cutscene.md)
- [fps-pacing.md](fps-pacing.md)

## Confidence key

- **Observed** — directly read from a decompiled function (address, size, the literal/API it references).
- **Inferred** — role assigned from the anchor + call context; not independently confirmed.
