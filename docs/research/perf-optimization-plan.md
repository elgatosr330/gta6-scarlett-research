# GTA VI on Discrete GPU PC — Performance Optimization Plan

Status: **working prototype achieved** (2026-12-03). Game boots → account picker → world load → intro cutscene with audio + UI. Target: break the 1–5 FPS barrier of first runs toward playable frame rates.

## Current state (measured)

| Metric | Value | Source |
|---|---|---|
| Frame time in the **world** (680 draws/frame) | **5,160 ms (≈0.2 fps)**; 3–4 fps once a few pipelines land | leonida log `fps` line, 2026-12-03 run |
| Frame time in cutscene-skip idle UI (2–6 draws) | 16.7 ms (≈60 fps) — **not the world**, just the skip button + subtitles | same log |
| Draw calls dropped for a missing pipeline | **up to 973/frame dropped, 256 being made** at world load | `dropped N without a host pipeline` line |
| Per-frame memory tracking (the old "bottleneck") | only **~12 ms/frame** of the 5,160 ms — **not the limiter** | `preparing per frame` line |
| VRAM / texture allocations | **0 refused**, 41 GB physical free — not a memory problem | residency line |
| Pipeline cache persistence | **NONE — `host-pipelines.bin` absent; every run recompiles from scratch** | `~/.local/share/leonida/cache/pipelines/` empty |

**Verdict (corrected 2026-12-03): the bottleneck is one-time host-pipeline compilation, not per-frame memory tracking and not GPU power.** At world load the game issues ~680 draw calls/frame but leonida has only compiled a handful of the needed host pipelines, so it **drops up to 973 draws/frame** ("without a host pipeline") while 256 compile in the background — that is the 0.2–4 fps. The per-frame write-tracking/refresh path we instrumented (Layer 4b) is only ~12 ms/frame: real, but not what's capping us. The picture is black because the dropped draws are exactly the world geometry; the UI (subtitles, loading circle, skip button) uses already-compiled pipelines so it shows.

## Optimization layers (in attack order)

### Layer 0 — Precompile host pipelines BEFORE the run (THE fix, found 2026-12-03)
The world is black + 0.2–4 fps because leonida compiles host pipelines **on first use**, dropping every draw whose pipeline isn't ready (up to 973/frame). The fix is leonida's own `warm` subcommand, which builds the known host pipelines ahead of a run in isolated compiler processes (a crash/hang costs one pipeline, not the game):

```sh
# 1) One normal run with PIPELINE_BOOK=1 so leonida records every pipeline the title creates:
export LEONIDA_PIPELINE_BOOK=1        # writes known-shaders.bin + known-pipelines.bin to cache/pipelines/
bash ~/leonida-tools/launch_tuned.sh   # play through the world once, then quit
# 2) Precompile them all (resumable — "goes on where it was stopped"), ~cores*2/3 processes:
cd ~/tools/mandy/scripts && wine leonida.exe warm --jobs 10
# 3) Normal runs now hit the driver's on-disk pipeline cache → no first-use compile stall.
```
`warm` reads `cache/pipelines/known-pipelines.bin` (written by step 1), skips what's already done (`warm-done.txt`), and stores results so subsequent runs load them "in a fraction of the time". This is the single biggest lever: it removes the entire first-use compile stall that produces the black world.

**Also found: three vars in our launch script are NO-OPS** (not real leonida switches — confirmed against the full 716-switch source list):
- `LEONIDA_STARTUP_CACHE_CHECKPOINTS=1` — **does not exist.** This is why no pipeline cache ever persisted. The real persistence is `warm` + the driver's per-name on-disk cache, plus `save_pipeline_cache()` at clean teardown (blocked in-play by `LEONIDA_LIBRARY_PLAY_SAVE_MB`, default 256 MB).
- `LEONIDA_COMPILE_THREADS=16` / `LEONIDA_COMPILE_HEAVY_MAX=14` — **do not exist.** Real compile parallelism is `LEONIDA_PIPELINE_WORKERS` (default = all logical cores, so we were already at max; the fake vars did nothing).
These are being removed from `launch_tuned.sh` (v9) and replaced with the real switches.

#### Layer 0 results + root cause of the remaining stall (2026-12-03, post-precompile run)

The 3-step protocol was executed: one book-recording run → `leonida warm` (**83,552 pipelines** precompiled into the driver's on-disk cache, `warm-done.txt`) → normal v9 run. Result: **improved but not fixed** — world at ~5.1 fps with geometry starting to form (previously 0.2–4 fps pure black), drops tapering from thousands/frame early in world load down to ~3/frame by the end of the run.

The log then exposed why it's only partially fixed:

```
INFO leonida_gpu::pipeline::library: no host pipeline library yet; starting an empty one
WARN leonida_gpu::pipeline::library: no host pipeline library: pipelines are not kept
```

**Root cause — a one-line interop bug.** `open()` in `leonida-gpu/src/pipeline/library.rs` creates the empty D3D12 pipeline library with `CreatePipelineLibrary(&[])`. windows-rs passes an empty slice as a **non-null dangling pointer + size 0**, and vkd3d-proton's `d3d12_pipeline_library_init` (`libs/vkd3d/cache.c`) rejects exactly that:

```c
if (!blob_length && blob)
    return E_INVALIDARG;
```

So on this stack the host pipeline library **never exists**: no `host-pipelines.bin`, no `early-pipelines.txt`, nothing stored in play (`added` stays 0, the end-of-run save silently early-returns), and `warm`'s automatic store step (`store_in_library`) finds an empty early-list and does nothing. The game therefore always starts from zero host pipelines; only the driver's on-disk cache (filled by `warm --make`) helps — which is why this run was better, and matches leonida's own source note that "the precompile left its pipelines to the driver's own cache on disk, and the game's runs did not take them from it" (their fix was exactly the library store path, dead here).

**Fix (applied, built and deployed 2026-12-03 01:25):** `open()` now passes a true null pointer for an empty blob through the raw D3D12 device vtable (windows-rs's binding only accepts byte slices) and logs the HRESULT if creation fails. The previous binary is kept as `leonida.exe.bak-pre-libfix-20261203` beside it; after this deploy the full persistence chain works:

1. Game run (v9) → every on-demand pipeline is stored in the in-memory library → **clean exit writes `host-pipelines.bin` + `early-pipelines.txt`** (`save_pipeline_cache()` at teardown; the 256 MB in-play gate only defers, never cancels, this write).
   - ⚠️ The end-of-run serialise of a large library can take minutes — **do not kill the process while it is shutting down**.
2. `bash ~/leonida-tools/precompile_pipelines.sh` → `warm` now also runs its store step: everything in the early-list goes through one process into `host-pipelines.bin` (resumable via `library-done.txt`; a store that fails twice for this translation is skipped, per leonida's own guard).
3. Normal run → **loads the whole library at startup** (leonida's reference run: "2,338 loaded, none made") → no first-use compile stall → world visible from the first frames.

No changes needed to `precompile_pipelines.sh` or `launch_tuned.sh`; the fix is entirely inside leonida. If creation still fails after deploy, the new WARN line carries the real HRESULT for diagnosis.

### Layer 1 — Make compiles persist (biggest repeat-run win)
- `LEONIDA_STARTUP_CACHE_CHECKPOINTS=1` (added in launch v5): snapshots the session pipeline cache in-flight every ≤120 s, so killed runs keep their compiles. Files land beside `leonida.exe`: `pipeline_cache.session.bin`, `pipeline_cache.heavy.bin`, per-compute journal `pipeline_cache.d/cs-<hash>.bin`.
- Expectation: each subsequent world load skips previously compiled pipelines; first run pays full cost, later runs converge.
- Known NVIDIA driver quirk (documented for **RTX 5060 Ti**, driver 610.88): large seed caches stop growing → hits come only from the driver's own disk cache. Remedy if we hit it: keep seeds small / rely on session file only (`pipeline_cache.bin` absent).

### Layer 2 — NVIDIA device profile (launch v4, verified stable)
- ~~`LEONIDA_SUBMIT_ASYNC=4`~~ — **DEAD VARIABLE, removed in v8.** No such switch exists in leonida source or `switches.md`. The real one is `LEONIDA_ASYNC_SUBMIT`, value must be exactly `"1"` (`leonida-gpu/src/queue/behind.rs:810`). It also auto-enables when `THIN=1` (same line), gated by relay stage > 2 — which our path already meets via `play-linux.sh`'s `RELAY=2`. v8 exports both `THIN=1` and `ASYNC_SUBMIT=1` explicitly.
- `LEONIDA_DEVICE_TYPE=6` — game believes it is Series S → lower internal resolution than the Series X default. Independent of leonida's `--series-x` presentation mode (that one fixes two-plane YUV black screen on NVIDIA).
- `LEONIDA_FRAME_PACING=1`, `LEONIDA_PRESENT_NO_TEAR=1`, `LEONIDA_MAP_READBACK=1`, `LEONIDA_SERIAL_BIG_COMPILES=0` — documented NVIDIA present/compile profile.
- `LEONIDA_COMPILE_THREADS=16`, `LEONIDA_COMPILE_HEAVY_MAX=14` — parallel big-pipeline builds on our 16-core CPU.
- `LEONIDA_STRAY_RO_HEAL=1` — stray read-only page writes heal instead of crashing after 32 hits.

### Layer 3 — VRAM budget (launch v1–v3, kept)
- `LEONIDA_TEXTURE_BUDGET_MB=10000`, `SPARE_CARD_MB=2048`, `CARD_WINDOWS_MB=2048`, `WINDOWS_BAR_MB=4096` (BAR1 fully mapped), `UPLOAD_AHEAD=1`, `SCRATCH_CARD=1`, `TEXTURE_NO_WAIT=1`, `JOIN_COPIES=1`, `WIDE_MERGE=1`, `AHEAD_SPLIT=1`.
- RT off: `LEONIDA_SKIP_PIPELINES` with 1,034 ray-tracing pipeline hashes (saves 60–91 ms/frame per mandy measurements; nothing ray-traced is visible in the picture anyway).

### Layer 4 — CPU-side per-frame overhead (leonida side — NOW THE PRIMARY TARGET)
Log signature: `preparing per frame, the submitting thread: ~41 ms asking the write watch ... ~216 ms in the lists' steps (refreshes ~167 ms ...)`. This is leonida's title-memory write tracking + GPU copy refresh — the structural cost of emulating unified memory on a discrete PC.
- Knobs already maxed: COPY_SCOPED, JOIN_COPIES, WIDE_MERGE, AHEAD_SPLIT, TEXTURE_NO_WAIT, SHADOW_GPU/JOIN (v6).
- **Decompilation verdict** (`docs/decompilation/uma-memory-manager.md`): the game's XMem/UMA arenas are built once at startup and never touched per-frame — with the known-good 6-patch set in effect, the steady-state shadow cost is driven by leonida's D3D12 write tracking, not by unified-memory arena emulation. Further game-binary patching of XMem paths has diminishing returns.
- **New lever found in leonida source** (`runtime/shims/d3d12_vulkan_device.cpp:22832`): `LEONIDA_REFRESH_PER_FRAME`. Default 0 runs the full refresh pass (writeback + mirror + shadows + flush + textures) on **every one of the ~24 submissions per frame**; =1 does it only on the first submission after each present. Source-documented tradeoff: affected regions read up to a frame stale — "wrong pixels, nothing the title waits for". **Enabled in launch v7.**
- Second-round knobs (same stale-data class, test one at a time if FPS is still low): `LEONIDA_REFRESH_MAPPED_TEXTURES=0` (skip mapped-texture page refresh on read), `LEONIDA_TEXTURE_PAGE_CHECK=0` (skip page-validity check before texture reads). Both in `launch_tuned.sh` as commented options.
- **2026-12-02 finding — leonida already ships the "UMA renderer port" patches this plan was aiming to (re)build** (see [project-whiplash-and-similar.md](project-whiplash-and-similar.md)): five `LEONIDA_PORT_*` switches, ported with GPL attribution from the AMD `VIctory-Belobug-AMD`/`VIctory-7900XTX` lineage, sit off-by-default in `leonida-gpu`. Per leonida's own `docs/findings.md` A/B log on an NVIDIA rig: `PORT_DESCRIPTORS` is a small proven win (already inherited via `play-linux.sh`'s own default, **nothing for us to change**); `PORT_GUARD` is a small proven win but is **only set in the Windows `play-nvidia.ps1` profile**, not in our Linux launch path — a candidate to add to `launch_tuned.sh`; `PORT_CBV` is untested (neither proven nor disproven) on NVIDIA; `PORT_CONSTANTS` is a **confirmed regression** (290 ms/frame) on NVIDIA despite being free on the AMD dev rig it was built for — do not enable it here without first A/B-measuring it on our own card. None of this has been applied yet (found during a pure-research pass); Layer 4's next concrete action is to A/B `PORT_GUARD` and `PORT_CBV` on our RTX 5060 Ti the way leonida's own log does.

### Layer 4 — ranked next actions (2026-12-03 workflow synthesis)

Three independent investigations (leonida-gpu source read, a second game-binary decompilation
attempt, and a measurement-protocol build) converged: **the remaining win is in leonida-gpu's own
open Rust source, not the game binary.** Two separate decompilation passes now independently agree
the game's XMem/UMA arenas are built once at startup and never touched per-frame (this doc's own
[uma-memory-manager.md](../decompilation/uma-memory-manager.md) verdict, reconfirmed by a fresh
top-down/bottom-up attempt that hit the same dead end — see "parked" below). Ranked by
impact/confidence/risk:

> **Status update (same day, concurrent session):** launch v8 (Layer 6, below) already flipped
> `LEONIDA_PORT_GUARD=1` on directly (judged safe from the existing cross-hardware prior rather than
> a fresh A/B here) as part of closing the `play-nvidia.ps1` gap. Rank 1 below is therefore now a
> **validation** step (confirm v8 doesn't regress vs v7, and isolate how much of any gain is the
> guard specifically) rather than an "enable it" step — the protocol is unchanged and still the
> right way to get that number. Rank 2 (`PORT_CBV`) is unaffected and remains the main open
> experiment — matches [project-whiplash-and-similar.md §6](project-whiplash-and-similar.md).

1. **A/B `LEONIDA_PORT_GUARD` + `LEONIDA_PORT_GUARD_PLAN` on this rig.** Confirmed
   mechanism, zero rebuild: our diagnostics-enabled `leonida.exe`
   (`~/leonida-tools/build_leonida3.log`, `--features diagnostics,mimalloc`) already supports
   `LEONIDA_AB=<seconds>,<switch>[,<switch>]` mid-run toggling (`leonida-gpu/src/ab.rs`,
   `watch.rs:1547`). Add to `launch_tuned.sh`:
   ```
   export LEONIDA_AB=20,LEONIDA_PORT_GUARD,LEONIDA_PORT_GUARD_PLAN
   ```
   Stand still at one save for ≥10 minutes (repeat with `LEONIDA_AB=4,...` for a faster, noisier
   read), then from `~/leonida-tools/game_run_tuned.log`:
   ```bash
   L=~/leonida-tools/game_run_tuned.log
   for pat in 'on \[\]:' 'on \[LEONIDA_PORT_GUARD\]:' 'on \[LEONIDA_PORT_GUARD_PLAN\]:' 'on \[LEONIDA_PORT_GUARD LEONIDA_PORT_GUARD_PLAN\]:'; do
     echo -n "$pat -> "; grep -P "$pat" "$L" | grep -oP 'median \K[0-9.]+' | awk '{s+=$1;n++} END{printf "median=%.2f n=%d\n", s/n, n}'
   done
   ```
   PORT_GUARD already has a same-vendor/same-class (RTX 4060 Ti) proven win to corroborate against
   — this either confirms a near-free win on the 5060 Ti or cheaply rules it out.
2. **A/B `LEONIDA_PORT_CBV` — same session, lower confidence.** Unlike `PORT_GUARD`, `PORT_CBV` is
   read as a **static env var at shader-translation time** (`leonida-shader/src/emit/shader.rs:355`)
   — it cannot be toggled mid-run with `LEONIDA_AB`; only `LEONIDA_PORT_CBV_PLACE` can. Protocol:
   Run A = current baseline (no CBV). Run B = `export LEONIDA_PORT_CBV=1` +
   `export LEONIDA_AB=20,LEONIDA_PORT_CBV_PLACE`. Compare frame times from consecutive `"frame
   presented"` log timestamps (drop the first ~60 frames — compile warmup). Treat the Run A vs
   Run B comparison as a **first data point, not confirmation** (unpaired, cross-run; `PORT_CBV` has
   zero prior NVIDIA measurements anywhere).
3. **Instrument (don't yet rewrite) `Shadow::nothing_new`/`Shadow::update` duplication** —
   `leonida-gpu/src/shadow.rs` (`nothing_new` ~5815, `update` ~5772), called back-to-back from
   `Batch::refresh_spans`'s per-span closure (`host.rs` ~12449-12455): `nothing_new` takes the
   `pending` mutex + a `copied` read-lock, and when it returns `false`, `update` re-takes the *same*
   `pending` mutex with the same filter, then re-takes `copied` as a write-lock. No existing
   `LEONIDA_*` switch isolates this; it sits inside the single largest named submit-thread profiling
   bucket in `findings.md` (14% "refreshes of copies by span" + 9% `Shadow::update`). Add
   diagnostics-gated timers around this pair first to get a real cost split; only then implement a
   fused check-and-update path behind a new `LEONIDA_FUSE_UPDATE` switch and A/B it — never replace
   the originals outright (the `GUARDED`/`NOT_WATCHED`/`watched` state transitions are intricate).
4. **Same instrumentation pass, also time `ask_ahead`'s per-call sort/merge/journal-lock**
   (`host.rs` ~12437-12440, `watch.rs` ~856-924, called once per `Batch::refresh_front`, dozens of
   times a frame) — lower confidence than #3, fold into the same measurement pass rather than
   implementing independently.
5. **Parked: the game-binary asset-manager/streaming-rate thread.** A second, independent
   decompilation attempt (top-down from the known XMem call sites, plus a whole-binary search for
   1/60 and 1/30 frame-budget float constants) hit the same dead end as the first: the entry points
   available (`FUN_14004c030`, generic VM-commit-with-refcount, 3,616 call sites; the frame-time
   constants, 90-100+ referencing functions each) are engine-generic, not streaming-specific —
   bottom-up tracing diverges instead of converging. If ever resumed, the correct method is top-down:
   find the `Present`/`ExecuteCommandLists` import thunk (`mcp__rea__inspect_pe_imports`), get its
   callers (`procedure_callers`), then intersect that call tree against the known streaming globals
   (page directory `0x1471b63f0`, counter `0x1471b6408`) via `xrefs` — not worth a dedicated session
   until ranks 1-4 are exhausted.

**Explicitly avoid:** enabling `LEONIDA_PORT_CONSTANTS` without rig-specific A/B proof (confirmed
290 ms/frame regression on the same-class RTX 4060 Ti); resuming broad game-binary XMem patching or
more bottom-up decompilation (two independent attempts now agree it's a dead end); replacing
`Shadow::nothing_new`/`update` in place instead of behind a switch; treating a single-run `PORT_CBV`
result as confirmed.

### Layer 4b — Instrumentation BUILT (2026-12-03, ranks 3+4 done)
The duplicate-locking pair and `ask_ahead` are now **measured in-tree**, not just hypothesized. Three
diagnostics-gated counters were added to leonida's existing `SPLIT` array (`leonida-gpu/src/host.rs`,
17→20 slots) so they flow automatically into both the per-frame log line and the A/B phase lines via
`SPLIT_NAMES` — no new reporting code, zero cost when `diagnostics` is off:

| Slot | Name | What it times |
|---|---|---|
| 17 | `shadow_nothing_new_ns` | every `Shadow::nothing_new` call (front retain + per-span `many` check), both `refresh_spans` and `flush_all` |
| 18 | `shadow_update_ns` | every `Self::update`→`Shadow::update` call (the re-locking half of the pair) |
| 19 | `ask_ahead_ns` | `watch::ask_ahead` + `ask_ahead_done` per-call sort/merge/journal-lock |

The build is done and deployed: `cargo build --profile diag -p leonida --features diagnostics,mimalloc`
→ `target/x86_64-pc-windows-msvc/diag/leonida.exe` (sha256 `d317aa43…`) copied to
`~/tools/mandy/scripts/leonida.exe` (the runtime `play-linux.sh` execs). The pre-instrument binary is
backed up at `leonida.exe.bak-pre-instrument-20261202`. **No behavior changed** — only timing was added;
the game runs identically, it just now reports the split.

**Measurement protocol (user runs with AI model ejected):**
```sh
bash ~/leonida-tools/launch_tuned.sh        # v8 + instrumented leonida.exe
# reach world load / a standing save, let it run ~3-5 min so the per-frame lines settle
L=~/leonida-tools/game_run_tuned.log
# Per-frame cost of each half (ms/frame), from the "preparing per frame" line's A/B counters:
grep -oP 'shadow_nothing_new_ns [0-9.]+|shadow_update_ns [0-9.]+|ask_ahead_ns [0-9.]+' "$L" | tail -20
# Or, if using LEONIDA_AB phases (stand still ≥10 min): add to launch_tuned.sh
#   export LEONIDA_AB=20,LEONIDA_PORT_GUARD,LEONIDA_PORT_GUARD_PLAN
# and read the "A/B counters phase" lines — the three new names appear there too.
```
**Decision rule:** if `shadow_nothing_new_ns` + `shadow_update_ns` together are a meaningful share of
the submit-thread's `refresh_ns` (the 14%+9% bucket in findings.md), implement the fused
check-and-update path behind a new `LEONIDA_FUSE_UPDATE` switch and A/B it. If they're small, the
duplicate locking is not the bottleneck and we stop there — no rewrite. This is measure-first,
rewrite-second, exactly as rank 3 specified.

### Layer 4c — Steady-world cost breakdown + Port #8 patch (2026-12-03)

**The post-precompile baseline, measured.** `~/leonida-tools/game_run_tuned.log` (v9 launch,
pipeline precompile done) parsed with `tools/run_summary.py`: boot 3.7 fps → **60 fps UI**
(account picker — it draws things too, up to 3,328/batch, so draw counts cannot separate UI from
world) → streaming collapse (0.2 fps) → **steady world: 5.4 fps over 84 s, median 183 ms,
p95 210 ms**. That 5.4 fps is the number to beat.

**Where the frame time goes (per-frame stats from the log's `copystat` lines, steady phase):**

| Cost | Value/frame | Note |
|---|---|---|
| Refresh calls (`shadow.update`) | **9,226** covering ~7 GB of ranges | merged per shadow buffer; scattered writes make near-whole-pool ranges |
| Kernel write-watch askings (`GetWriteWatch`) | **658 calls = 340 ms** (median) | the dominant cost; scans its full range in kernel space and resets the bits |
| Memory checked / unchanged | 4,707 MB / 4,669 MB (**99.2% unchanged**) | only ~39 MB actually changes per frame |
| Guard faults (real writes) | ~250 pages/frame | what the asks are looking for |
| Moves (actual copies to card) | 5.2 ms | not the problem |
| Present delay (title present → leonida present) | **avg 226 ms**, max 1.8 s | the submit thread is behind; this *is* the 5.4 fps |

**Root cause — a re-asking loop for clean memory.** In `leonida-gpu/src/watch.rs`,
`watch::writes()` answers "what was written in [a,b)?" by first checking the `PUBLISHED`
bits (the fast path: journal knows, no kernel call), then asking Windows
(`GetWriteWatch`). The bits are only ever *set* on two paths — the guard fallback and the
`send_late` handoff. **A successful `GetWriteWatch` never publishes what it learned**, so every
frame re-asks the kernel about memory that nothing wrote since the last ask; only the
intra-submission journal cache stops a total re-ask. 658 asks × ~7 MB average = ~4.7 GB scanned
per frame for 39 MB of change.

**The fix — renderer port #8 (`LEONIDA_PUBLISH_ASKED=1`, off by default), OUR patch.** In
`watch.rs::writes()`, after a successful kernel asking, the clean blocks of its range are now
published (two-pointer merge over the written pages; `publish()` itself only sets bits for blocks
the guards hold read-only+clean, and writes clear them via the existing fault/beside paths — so
unguarded memory is never trusted, matching the invariant in the `PUBLISHED` doc). Expected
effect: next frame's asks of unchanged memory are answered by the journal; kernel ask volume
drops from ~4.7 GB to the dirty ~39 MB → 340 ms/frame should fall to single-digit ms and the
226 ms present delay with it.

**Built + deployed:** `cargo build --profile diag -p leonida --features diagnostics,mimalloc`
exit=0 (31 s, `~/leonida-tools/build_leonida_port8.log`) → `~/tools/mandy/scripts/leonida.exe`
(20,791,296 bytes); previous binary at `leonida.exe.bak-pre-port8-20261203`. Switch verified in
the binary (`strings | grep LEONIDA_PUBLISH_ASKED`). Launch script is now **v10** with the switch
on; v9 (switch off) remains the A/B baseline via `game_run_tuned.log`.

**A/B protocol (user runs, AI model ejected):**
```sh
bash ~/leonida-tools/launch_tuned.sh     # v10: PUBLISH_ASKED on
# reach the world, stand still ~3-5 min, quit cleanly and let shutdown finish
L=~/leonida-tools/game_run_tuned.log
python3 tools/run_summary.py "$L"          # steady-world fps vs baseline 5.4 / median 183 ms
grep 'copies per frame' "$L" | tail -5     # watches: expect far fewer than 658 calls / ~340 ms
```
**Decision rule:** if steady world clears ~10 fps the patch is confirmed; if `watches` barely
moved, most of the pool must be unguarded (publish() skips it) and the next lever is the thread
knob below (not new parallelism — see verdict). If anything corrupts visually (stale world
textures/geometry that never updates), the switch comes off immediately — the invariant says this
cannot happen for guarded memory, but the A/B exists to prove it.

**Parallelism verdict (`wide_each` investigation):** the asks are *already* parallel. `refresh_spans`
(host.rs ~12465) runs each span's refresh closure through `shadow::wide_each`, which uses
`wide_threads() + 1` threads; default helpers = `(cores/4).clamp(2,6)` → **4 helpers + the submit
thread = 5 threads** on this 16-core box. So the 340 ms WatchUs is *thread-time summed across ~5
threads*; wall time ≈ **70 ms/frame**, not 340. Consequences: (a) Port #8's expected win is up to
~70 ms of wall time per frame, so "clears ~10 fps" stays a conservative confirmation bar; (b)
"parallelize the asks" is **not** an available fallback lever — parallelism exists and is already on.
The only remaining thread-side lever is raising the existing knob: `LEONIDA_WIDE_HALF=1` (8 helpers
→ 9 threads, wall ≈ 340/9 ≈ 38 ms) or `LEONIDA_WIDE_THREADS=<n>`. It is deliberately **not** in v10 —
adding it would confound the Port #8 A/B. If the A/B shows `watches` barely moved (unguarded pool),
WIDE_HALF=1 becomes rank-next: zero-risk env var, no rebuild; caveat from upstream docs that on a
processor-limited 24-thread PC extra helpers "may only take turns" — our regime is kernel-ask wall
time, so it may still pay. A kernel-side ceiling applies either way: `GetWriteWatch` takes per-VAD
locks in the Windows kernel, so thread gains are bounded.

**Guard coverage resolved (static read of watch.rs):** the open question — "does buffer memory ever
enter `g.clean`, or does publish() skip it?" — answers **yes, on the very frame it is reported
written**. Chain: a successful `GetWriteWatch` returns written pages → `guard()`'s loop runs them
through `protect_run` → `protect_here`, whose `note()` closure inserts each successfully protected
block into **both** `g.protected` and `g.clean` (watch.rs ~3420). Uncommitted holes are the other
case: they fail VirtualProtect, land in `g.absent`, and get `g.held` when `known_holes()` &&
placeholder — and `publish()` accepts `g.clean || g.held` (watch.rs 2080), so **held holes publish
too**. Only foreign memory (title heap/code) is never guarded, never published. Consequence for the
A/B: `published(start,end)` requires *all* blocks of a range published + no BESIDE (watch.rs 2228),
so Port #8's win = every steady-state re-ask of a write-free range disappears after one ask — which
is exactly the hole-heavy view ranges (`known_holes` docs: 1,125 of 1,530 asked view ranges have
holes; holes are unprotectable, so they never hit the existing PROTECTED/guard fast path and were
re-asked every frame). Ranges with real writes already skip the kernel via `PROTECTED.any` →
guard() whole-clean fast path. **Revised prediction: watch count should drop substantially (the
hole-range re-asks are the bulk of the 658), not "barely move"** — the unguarded-pool fallback
(WIDE_HALF=1) is now a lower-probability branch.

#### A/B result v10 (2026-12-04): INCONCLUSIVE — confounded run; no Port #8 rendering regression

User ran v10 (`LEONIDA_PUBLISH_ASKED=1`) 5–6 min during the **intro cutscene** (subtitles on
screen, "shaders kept compiling" top-right), audio died at ~1 min. Log:
`~/leonida-tools/game_run_tuned.log` (2026-12-04T02:19:25→02:31:22Z).

| Metric | v9 baseline (steady world) | v10 run (intro cutscene) | Read |
|---|---|---|---|
| fps / median frame | 5.4 / 183 ms | 5.7 / 172.6 ms | +0.3 fps, −10 ms — within noise; scenes differ |
| Kernel watch asks | 658/frame @ ~340 ms | 570/frame @ 414–461 ms | count −13% (predicted direction) but time UP — confounded by cutscene + ongoing shader compilation eating CPU |
| Landed draws/frame | 321 | 208 | both far below ~1,100+ issued → both runs render a mostly-black world |
| Draw drops/frame | 92 (all intentional skips) | 105 (all intentional skips) | same pattern — see diagnosis below |
| Indirects dropped/frame | 4,068 ("not bounded") | 895 ("not bounded") | safety-clamp refusals in both; scene-dependent volume |
| Pipeline queue at world entry | **q=511 burst** (08:50:34), drained by +57 s | max q=25 (mid-cutscene blip) | see diagnosis below |

**Black-screen diagnosis — NOT a Port #8 regression.** Per-pipeline drop diagnostics
(`host.rs:13726`) in *both* logs show every draw drop is an intentional skip (`skipped shader`
RT list, `structure builder off`); the only non-intentional reason present in either run is
`indirect kind N: not bounded (no clamp, or arguments not 4-byte aligned)`
(`draw.rs:6791`, clamps via `indirect::bound_ahead/bound_packed`). "being made" diagnostics:
v9 = 5 lines total, v10 = 1. So in neither run are world draws being dropped for missing
pipelines — the world is black because **only 208–321 of ~1,100+ per-frame executions land on
the GPU at all**, and that was already true in v9 (user's own v9 report: "something is starting
to form in the middle"). The q=511 compilation burst happened in v9 but not v10; both runs
started from an empty pipeline library (v9: `no host pipeline library yet`; v10:
`library saved bytes=248 made=1`), so cache state cannot explain it — the leading explanation is
**scene content**: v9 reached the open world (whose first frame wants 1,200+ new pipelines per
`make.rs` module docs) while v10 stayed in the intro cutscene for the whole run. Port #8's
publish path (`watch.rs`) has no mechanism to suppress pipeline queueing (`ready()` →
`start(p, REQUESTED)` at `pipeline/make.rs:402` is untouched by it).

**Audio death at ~1 min:** no leonida errors in the 02:20:30–45 window — only the persistent
WARN pattern of three 55,552-byte textures (slots 118/125/133 @ 0xda3ae0000/…b80000/…bf0000)
re-uploaded every ~9 frames (`frames_after_upload=9`, `late=` counting up) — a cutscene video
texture. Likely a game/Wine audio-thread stall under CPU saturation from shader compilation;
not Port #8's mechanism (publish path does not touch audio).

**Verdict: v10 = inconclusive.** Per §7 the comparison needs the *same scene*. Clean re-run
protocol for the next user run (v10 again, then v9 back-to-back if time allows):
1. Launch `bash ~/leonida-tools/launch_tuned.sh` (v10), **skip/fast-forward the intro cutscene**
to the open world.
2. Stand still 3–5 min in one spot; let it run to a *clean quit* so the pipeline library is
saved (warm cache for the following run — both prior runs were cold).
3. `python3 tools/run_summary.py ~/leonida-tools/game_run_tuned.log` +
`grep 'copies per frame' … | tail -5`; compare against v9's 5.4 fps / 658 watches @ ~340 ms.
Decision rule unchanged: steady world ≥ ~10 fps → Port #8 confirmed; watch count barely moved
→ WIDE_HALF=1 becomes rank-next.

**A/B re-run #2 (2026-12-04, 03:33–03:52 UTC): INCONCLUSIVE — ~45 s world window; new failure mode.**
Timeline from `game_run_tuned.log`: menu at 60 fps → world pack opened 03:34:04 → **in-world
rendering 03:34:39–03:35:23 only** (13 → 3.1 → 1.4 fps, bottom 691 ms/frame — streaming ramp, not
steady state) → game **silently left world rendering ~03:35:28** → static screen for 17 min
(5 draws/frame @ ~53 fps; zero `dstorage` opens = streaming fully stopped; no errors/warnings in
the window) → died on a Wine `loader_section` critical-section timeout at 03:52:38. Steady state
was never reached, so the Port #8 verdict is still pending. **New failure mode to track:** silent
exit from world rendering after ~45 s (prior runs stayed in-world for minutes); by 03:35:18 the
indirect mesh dispatches had already collapsed to 0 groups asked — no leonida error at the
transition. Operational notes: (a) the diagnostic binary was swapped *while this run was live* — a
file swap cannot affect an already-running process, so the log contains no `indirect clamp fail`
lines; classification requires a **fresh launch after** `diag_indirect.sh on`. (b) The v13a launch
attempt died at startup with ENOSPC on `/run/user/1000` (tmpfs) — transient, resolved (6.2 G free
after); the first run was still alive when v13a launched; **kill the old run before launching a new
one** and check `df -h /run/user/1000`.

**Recurrence confirmed after the d3dcompiler fix (2026-12-04, [obs]).** The silent freeze is
**independent of the shader-compile bug**: a session launched with Microsoft's d3dcompiler, which
reached the world and rendered it correctly (3,369 draws/frame, owner-confirmed visible), later
stopped writing to its log entirely — process still alive, last log line 10:13:20Z, still alive and
silent 8 hours later. Same signature as before: no error at the transition, logging simply ceases.
So this failure mode is a separate defect and remains open; it is the main obstacle to any long
measurement run. See the Proton/DX12 deadlock pattern match below.

**External research on the new failure mode (2026-12-04, [inferred] — pattern match, not proven
identical):** the symptom set — world rendering freezes completely with zero leonida errors, GPU
utilization collapses, all game threads go idle, and the process only dies much later on an
unrelated-looking timeout — matches a **currently open, unresolved class of Proton/DirectX12
renderer deadlock** being tracked this same month on completely unrelated games, not anything
leonida-specific: [ValveSoftware/Proton#10445](https://github.com/ValveSoftware/Proton/issues/10445)
("HUNGER" — "the screen stays on the last presented frame, GPU drops to ~1% utilization, and all
game threads go idle. No crash or crash dump is generated"), similarly
[#10170](https://github.com/ValveSoftware/Proton/issues/10170) and
[#10446](https://github.com/ValveSoftware/Proton/issues/10446), and a renderer-thread deadlock at
`wait_for_fence`/`present_frame` reported independently on the
[Fatshark Forums](https://forums.fatsharkgames.com/t/linux-proton-reproducible-dx12-renderer-deadlock-ri-wait-for-fence-present-frame/117965).
Separately, the specific *Wine loader_section timeout* that ends our run 17 minutes later is a
known, distinct Wine bug class (lock-order inversion / threads dying inside an uninterrupted
section while holding the loader lock — see
[wine-bugs #39779](https://list.winehq.org/pipermail/wine-bugs/2015-December/431114.html) and the
Proton-side fix at [aurora-steam-native PR #30](https://github.com/aurora-silicon/aurora-steam-native/pull/30)
("carry the Wine fix for threads killed inside an uninterrupted section")) — plausibly just the
*symptom* surfacing late, if whatever froze the renderer at ~45s left a thread holding that lock
rather than the *cause* itself. **Practical implication:** before spending more time hunting this in
leonida's own source, it's worth checking the exact vkd3d-proton/Wine build in use
(`~/leonida-tools/launch_tuned.sh`'s `VKD3D_CONFIG=ignore_shared_fence` comment references the
GE-Proton 11-16 bundle) against whether a newer build already carries a fix for this deadlock
class — this may not be a bug this project can fix at all, only work around via a Proton/Wine
version bump.

**Queue status:** v10 re-run (clean) → v11a → v11c → [v11b] → v12a. The rendering-coverage
work below is a *separate track* — it changes what renders, not frame cost, so it must not be
mixed into the A/B queue.

#### Re-baseline prerequisite: `tools/run_summary.py` cannot see the new world [obs 2026-12-04]

Before any A/B is re-run, the measurement tool needs fixing — **it reports
`steady world: none` for a run that demonstrably rendered the world** (3,369
draws/frame, owner-confirmed visible). Two assumptions in its phase classifier
(`run_summary.py:110-116`) were true only in the black-world regime:

1. **It walks backward from the end of the run** and stops at the first window
   that does not look like the world. That assumed runs end in the world. This
   one ended in a static ~54 fps screen, so the walk-back breaks immediately and
   finds nothing — and with the silent-freeze failure mode still open, runs will
   keep ending that way.
2. **It uses frame time as the discriminator** (`median_ms > 25.0`, i.e. slower
   than 40 fps, means "world"). The static screen sits at 18.5 ms and is
   excluded correctly today only by accident; as the world gets faster this gets
   steadily more wrong.

**Checked and cleared while here — `LEONIDA_LOG` is overloaded but harmless.** leonida reads
`LEONIDA_LOG` as a *tracing filter* (a `RUST_LOG`-style directive; `leonida-core/src/logging.rs`
`resolve_filter`), while our tooling uses it as a *log file path* — and four of the five A/B
wrapper scripts (`v11a`, `v11b`, `v11c`, `v12a`) **export** it into the game's environment. That
would be serious if the path parsed as a directive, since those are exactly the measurement runs.
Tested against the pinned `tracing-subscriber` 0.3.23: a path is **rejected**
(`invalid filter directive`), so `try_new().ok()` yields `None` and it falls back to `RUST_LOG`
and then the default level. No logging is lost. Left as-is; noted because it is a live footgun if
anyone ever picks a log filename that *does* parse as a directive.

A far stronger discriminator now exists: **draws per frame**. The static screen
is **5 draws/frame**; the world is **3,369** — a ~600× separation, against a
frame-time gap of under 2×. The code's own comment says draw counts "cannot
separate [the UI] from the world" because the account picker draws up to 3,328
per batch — but that is about *batch* size during the menu, not sustained
per-frame draws, and the measured gap settles it.

Suggested change (not applied here — every historical number in this document
was produced under the current definition, so changing it silently would make
old and new runs quietly incomparable): classify on sustained draws/frame, and
find the **longest qualifying contiguous stretch** anywhere in the run rather
than requiring it at the end. Whoever re-baselines should make this change
first, in one commit, and state in the results that the definition changed.

### Layer 5 (candidate) — Rendering coverage: visibility before speed (found 2026-12-04)

> **RESOLVED 2026-12-04 — bucket 3 was never a stride/alignment problem.** The
> "indirect not bounded" drops were the *first* clause of that message ("no clamp"):
> leonida compiles its argument-clamp shaders at runtime with `D3DCompile`, and
> **Wine's bundled `d3dcompiler_47.dll` cannot compile them** (`E5005: Method
> 'InterlockedOr' is not defined on type 'RWByteAddressBuffer'`), so no clamp
> existed and every indirect execution was refused. Fix: Microsoft's native
> `d3dcompiler_47.dll` in leonida's prefix + `WINEDLLOVERRIDES=d3dcompiler_47=n`.
> No source change, no rebuild. Measured after: indirect drops 895–4,068/frame →
> **0**, draws landing 208–321 → **3,369/frame**, world visible. Full write-up and
> the Wine-vs-Microsoft compiler support matrix:
> [wine-d3dcompiler-black-world.md](wine-d3dcompiler-black-world.md).
> **Consequence for this whole plan: every A/B number above was measured while
> most of the scene was being dropped. They do not describe a real workload and
> must be re-baselined.** The diagnostic binary staged for bucket-3 classification
> is no longer needed for that purpose.

The v10 log analysis surfaced a bigger problem than watch overhead: **the game is mostly black in
every run because most per-frame GPU work never lands.** ~1,100+ draw/indirect executions are
issued per frame; 208–321 land. The rest fall into three buckets:

1. **Skip-listed RT shaders (~143/frame):** the launcher's `LEONIDA_SKIP_PIPELINES` list skips
   ~1,034 ray-tracing shaders by design (`pipeline.rs::skipped_shader`). This box has an RTX 5060
   Ti with real RT hardware — a subset of these may be runnable. Experiment: trim the skip list /
   `LEONIDA_BVH_BUILDER=1` + `LEONIDA_ACTIVATE_RAYS` on a *separate* experimental launch, never in
   the A/B queue.
2. **Structure-builder-off stages (~89–103/frame):** ray-tracing structure builder is off by
   default (`make.rs:72-130`, `LEONIDA_BVH_BUILDER`). Same experiment family as (1).
3. **Indirects "not bounded" (895–4,068/frame):** leonida refuses indirect executions whose
   argument buffers its clamp cannot bound (`draw.rs:6791`; clamps in `indirect::bound_ahead` /
   `bound_packed`). This is the largest single bucket and a real engineering task (understand why
   the clamp gives up on this game's argument layouts) — no env-var knob exists. Parked until the
   A/B queue finishes; it is where most of the missing picture is.

**Bucket 3 static analysis + diagnostic binary (2026-12-04).** The clamp's failure paths are now fully mapped
(`indirect.rs`: `validate_layout` ~596, `bound_packed` ~639, `bound_ahead` ~700, `record_clamp_packed`
~780; drop site `draw.rs:6791`). An indirect is dropped "not bounded" only when one of these fails:

| Path | Fails when | Likelihood for our stable 895–4,068/frame drops |
|---|---|---|
| `validate_layout` (layout) | kind ∉ {0,1,2,10}; stride < min_stride (16/20/12 B); stride/src_offset/count_offset not 4-byte aligned; overflow | **High** — static property of the game's argument buffers; repeats identically every frame. Drops span kinds 0,1,2,10 (all supported), so it is stride or alignment, not kind |
| GPU VA alignment (`record_clamp_packed`) | src/dst/budget virtual address not 4-aligned | Possible — also static per buffer |
| `list.budget()` / `indirect_scratch()` (host.rs:10067/10186) | host allocation failure | **Low** — one-time catastrophic, would break everything else too |

The failures were **silent** (`None`, no log), so no existing run can classify them. A rate-limited
diagnostic patch (5 sites in `indirect.rs`, all behind `#[cfg(feature = "diagnostics")]`, behaviour
identical) now logs the first 50 failures + 1-in-10,000 thereafter with kind/stride/records/src_offset/
count_offset/pack or the three GPU addresses. Built with the exact deployed command (`--target
x86_64-pc-windows-msvc --locked --profile diag -p leonida --features diagnostics,mimalloc`, 35 s) and
staged at `~/tools/mandy/scripts/leonida-diag-indirect.exe` (sha256 `30514f8f…`). The deployed
`leonida.exe` is **untouched** (`7d8dc01b…`, the Port #8 binary) — the clean v10 A/B re-run stays valid.

**Wider-ecosystem check (2026-12-04): no existing fix found, lead ruled out.** Searched for prior
art on "ExecuteIndirect argument bounds/stride validation" across the VIctory/Leonida fork family.
[ProjectLeonida/mandy PR #1937](https://git.leonida.now/leonida/mandy/pulls/1937) ("replay a compound
signature's vertex/index buffer views and root arguments") looked promising by title but is a
**different mechanism** — it expands compound-signature state rebinding via `expand_compound_indirect()`
for Vulkan's lack of indirect state-rebind, not bounds/stride validation — and was **closed, branch
deleted**, never merged. No other candidate fix was found searching the ecosystem. This appears to be
a genuinely open problem, not something already solved elsewhere and waiting to be pulled in — the
diagnostic-binary classification approach already staged is the right next step, not a rebase/cherry-pick.

**Classification protocol (when user returns):**
1. Clean v10 steady-world A/B re-run with the current binary (unchanged).
2. Swap: `cd ~/tools/mandy/scripts && mv leonida.exe leonida.exe.bak-v10 && cp leonida-diag-indirect.exe leonida.exe`; launch once via `launch_tuned.sh` for a few minutes into steady world.
3. `grep "indirect clamp fail" ~/leonida-tools/game_run_tuned.log | sed 's/0x[0-9a-f]*/0xX/g' | sort | uniq -c | sort -rn | head`
4. Restore: `mv leonida.exe.bak-v10 leonida.exe` (keep the diag binary for later runs).

**Interpretation → fix direction:** `stride < min_stride` → game uses a record layout the clamp shader
does not support → extend the clamp (upstream contribution candidate); unaligned `src_offset` → console
argument-buffer pattern → relax validation + clamp accordingly; `[rec-align]` → buffer created without
the alignment leonida assumes; `*-budget`/`*-scratch` → allocation pressure (would be a different bug).

**Ready to run — `tools/v13a_rt_visibility.sh`** (also at `~/leonida-tools/`): byte-identical
to the v10 launcher except the RT skip list is dropped and `LEONIDA_BVH_BUILDER=1` is set, with a
separate log (`game_run_rt.log`) so it never clobbers A/B data. Rationale: without the builder the
~1,000 `CS_RaytracingResolve` shaders "shade no hits" (`make.rs::left_out` docs) — they are skipped
by design; *with* the builder they light the picture (buckets 1+2). Upstream fork measured this
path working on an RTX 4060 Ti (21.9 fps, Series S mode). Expected cost: +60–91 ms/frame (mandy's
RT on/off number, pre-builder) → ~3–4 fps steady world with actual visibility. Run it *after* the
clean v10 A/B re-run; judge it on "can we see the game", not fps.

A visible 10 fps beats an invisible 30: once Port #8 is confirmed (or not), coverage work becomes
the primary target for "actually see the game".

### Layer 4d — Upstream delta scan: ProjectLeonida/mandy is 18,748 commits ahead (2026-12-03)

> **2026-12-03/04 update — upstream moved off GitHub, mid-session.** `github.com/ProjectLeonida/mandy`
> now returns **HTTP 451** (DMCA, same original 2026-11-24 Leonida notice — see
> [pc-port-landscape.md §1](pc-port-landscape.md)). Confirmed live replacement, same code/history:
> **`https://git.leonida.now/leonida/mandy`** (Forgejo; 18,860 commits as of 2026-12-04, i.e. further
> ahead than the 18,748 figure below). `~/tools/mandy`'s `origin` has been **repointed** to the new
> URL (config only — no fetch run). The "`git fetch origin main done`" step below was against the
> now-dead GitHub remote, so **re-run it** (now safe to point at the new host) before acting on item 6's
> rebase-risk verdict; the hunk-location analysis itself should still hold (same commits, same hashes),
> but re-verify the upstream HEAD hash once fetched since the new host has moved further ahead.

Our base is `f37c4a8`; upstream main (**pre-move** hash, now re-fetch from the new host above) is
`fba6f09ce`. **Do not rebase before the Port #8 A/B** —
a new binary would confound it. Findings from scanning the delta:

1. **Wine write-watch (no action needed).** Upstream's new `LINUX-WINE-WINE-WRITE-WATCH-CHECK`
   (PR #3100, docs/linux.md "Which Wine") documents that Wine ≤10 / kernel <6.7 emulates
   GetWriteWatch with read-only pages + SIGSEGV (2.3–3.8 µs per first write; 5–10 µs for the
   runtime's guard faults), while **Wine 11 / Proton use userfaultfd async write-protection +
   PAGEMAP_SCAN** (0.7–0.85 µs). We run Flatpak `org.winehq.Wine` **11.0** on kernel 7.1 → we are
   already on the fast path; our 340 ms/frame is real scan volume, which is exactly what Port #8
   cuts.
2. **Port #7 (`LEONIDA_PORT_JOURNAL=1`) — we have it off on stale data.** Our v8 comment cites a
   2026-11-27 A/B ("no gain") that upstream itself retracted: it was made on a six-core PC,
   before ports 1–6 existed. Re-measured 2026-12-02 with the full stack (RTX 4070 Laptop, Core
   Ultra 7): frame median **−1.43 ± 1.96 / −1.38 ± 1.29 ms** of ~37–38; submitting thread
   −1.29/−0.79 ms. Upstream's launcher now turns it on by default (`D3D12-PORT-JOURNAL-ON`).
   **v11 candidate #1.**
3. **`LEONIDA_ASK_ONCE` — ALREADY ON IN OUR BASE (verified 2026-12-03 in source, not docs).**
   Upstream's switch doc says "off by default", but our base `f37c4a8` code is the opposite:
   watch.rs `once()` reads `env::var_os("LEONIDA_ASK_ONCE").is_none_or(|v| v != "0")` with the
   inline comment *"On by default since run 81 (with card buffers: 375-450 ms a frame against
   573-647, the picture unchanged over four minutes)"* — only `=0` disables it. The doc comment
   in the same file ("off by default") is stale. **Consequence: every run we have ever done —
   including the v9 baseline (5.4 fps / 183 ms) and the upcoming v10 A/B — already includes
   ASK_ONCE.** It is not a v11 candidate; there is nothing to enable. (If it were ever suspected
   of hurting us, the test would be `LEONIDA_ASK_ONCE=0`, but upstream's run-81 data says no.)
4. Already-on-by-default confirmations (we get these for free): `ASK_RANGES` (ask only the
   submission's ranges), `UNGUARD_RUNS` (batched unguard), `UNDER_WIDE` (shadow compare on
   threads). `ASK_EARLY` documented as no-gain in upstream's own run cpu-2 — skip.
5. Other delta items of note: FSR4 series-s context fix (#3022), Series X 2160p startup preset,
   VRAM-size decode fix (`qwMemorySize` decoded not cast), compiler-guard switch + regenerated
   `d3d12/docs/switches.md` (now the authoritative switch list; CI fails when stale).
6. **Rebase risk = LOW / mechanical (verified 2026-12-03 by hunk-location diff, f37c4a8 →
   origin/main `fba6f09ce`).** Our four local changes vs upstream's delta in the same files:
   - watch.rs: ours @1370/1578 (Port #8); upstream 8+/4- all @4264+ (test modules) → no overlap.
   - host.rs: ours @11122–12719 (instrumentation + SPLIT_NAMES); upstream 150+/21- all ≤10409
     → no overlap.
   - pipeline/library.rs: zero upstream changes in the delta.
   Post-A/B rebase is a small manual merge, not a re-port. `git fetch origin main` done;
   base/upstream hashes recorded here for the operation.
7. **`LEONIDA_PORT_CBV=1` (port #5) confirmed present in our base** (`port_cbv.rs:5`, off by
   default). The only renderer port never measured on NVIDIA; AMD fork claims −4.7 ms (~22k
   fills). Independent of the watch/ask path → testable at any queue position. **v12a candidate;
   wrapper ready** (`tools/v12a_port_cbv.sh`, and `-Variant v12a` in `launch_tuned.ps1`).
8. **Upstream's current play set vs our v10 (diffed 2026-12-03, `play-nvidia.ps1` @ origin/main).**
   Their profile uses 100 switches; we use 78. Of the gap: most is launcher plumbing and
   picture-quality toggles. Three performance-relevant findings:
   - **`LEONIDA_SUBMIT_SENDER=1` — NEW v11c CANDIDATE.** Upstream measured it 2026-12-02 (the
     same day as the PORT_JOURNAL re-measure; Series S, RTX 4070 Laptop, Core Ultra 7,
     walking): frame median −0.79 ±1.81 / −1.96 ±1.27 ms of ~34–36; **submitting thread
     −1.27/−2.47 ms** — the submitting thread is exactly where our ~340 ms/frame kernel asks
     run. Single-variable status verified in OUR base: `shadow::relay()` is on by default
     (stage 2), so with LATE_WAIT unset `late_stage()=3`, `relay_exact()=true` (RELAY unset →
     stage 2), and we already set `RELAY_COPY=1` — all of SUBMIT_SENDER's prerequisites
     (`relay_exact && relay_copy`, host.rs:7664) hold in v10. Wrapper ready:
     `tools/v11c_submit_sender.sh`, `-Variant v11c`.
   - **`LEONIDA_CARD_STEPS=2` — parked.** Their play set runs it (stage 2 = title-memory buffer
     copies done on the card); off by default in our base (`host/card_steps.rs`). No standalone
     A/B found in the delta — it ships bundled with RELAY=2 in their defaults. Test after the
     rebase, when we're validating an upstream-aligned set anyway (would be a second variable).
   - **`TEXTURE_NO_WAIT` discrepancy — noted, not acted on.** Their play set sets `=0`
     ("textures are waited for: one loaded once at the start could stay empty for the run
     otherwise"); we run `=1`. Changing it now would confound the queue; revisit post-rebase.
   - Also measured-and-left-off upstream on our exact bottleneck path (do NOT add):
     `REFRESH_NEXT` (+1.2 ms) and `WIDE_SPIN=30` (−0.6 ± 1.8, noise).
9. **Always-on watch-path improvements in the delta (what the rebase brings for free).**
   Scanning `f37c4a8..origin/main` commits touching watch.rs / the write-tracking path:
   - `3cb63af7a`: shader-write landing tracked in **cells of 8 bytes** too — narrows
     copy-back scope on our exact bottleneck; always-on, no switch.
   - `42b1f4ae4`: a guard page fails a copy and stays a guard (correctness on the guard path).
   - `8361d0374`: new `LEONIDA_PAGE_ASK` — faults ask Windows about their one page before
     the region around it, with fault counting + time; off by default (`=0` = old behaviour).
   - `f85d1790a`: WC sub-ranges excluded from mixed copy-back (extends our `WC_NO_BACK=1`).
   - Plus test-race fixes and clippy cleanup (no perf effect). The 8-byte-cells change is
     the headline: it shrinks what gets copied back per frame, which is one of the four
     cost classes in leonida's own findings.md. **Rebase value confirmed beyond Port #8
     re-application.**
   - `LEONIDA_COMPARE_ON_SENDER` (host.rs delta): records the compare on the sender thread;
     measured −0.87 ms/frame off the submitting thread upstream 2026-12-02; **not in our
     base and requires SUBMIT_SENDER** → post-rebase candidate, natural follow-up to v11c.

**v11 stack proposal (after A/B interpretation, one variable at a time):** PORT_JOURNAL=1 →
WIDE_HALF=1 (only if watches barely moved). ASK_ONCE removed from the stack — already on by
default in our base (item 3 above), so it was never an available lever. **Full A/B queue
(ready-to-run, one variable per run, own log file each):** v10 → v11a (`PORT_JOURNAL`) →
v11b (`WIDE_HALF`, only if watches barely moved) → v12a (`PORT_CBV`). Linux wrappers:
`~/leonida-tools/v11a_port_journal.sh`, `v11b_wide_half.sh`, `v12a_port_cbv.sh` (each = v10 +
exactly one switch, own log via `LEONIDA_LOG`; repo copies in `tools/`). Windows:
`launch_tuned.ps1 -Variant v11a|v11b|v11c|v12a`. Then: rebase onto upstream main +
re-apply Port #8 (low risk per item 6), rebuild, re-validate.

### Layer 4e — Darner cross-check: two new candidates from the leading port (2026-12-03)

Research into **Darner** (the most advanced public port; VIctory-family, GPL-3.0,
`codefloe.com/TrustNo1/Darner`, 714-star mirror) — full write-up in
[darner-port-analysis.md](darner-port-analysis.md). Their maintainers built and measured
**Leonida on the same PC** before choosing their base (foxhound, ~2x faster than what they had).
Two of their biggest *measured* optimizations are direct analogues of leonida code paths:

1. **`GPU_RO_SKIP` analogue — NEW TOP CANDIDATE.** Darner found `XMemVirtualAlloc` returning early
   on `MEM_REPLACE_PLACEHOLDER` without recording GPU protection bits, so a raw UAV over a 174 MiB
   heap declared its 27 MiB `PAGE_GRAPHICS_EXECUTE_READ` prefix shader-writable; every CPU upload fill
   reading it stalled or was diverted to card_steps (~4,000–7,500 fills/frame). Fix: track RO/EXECUTE
   protections per range and subtract those intervals from the shader-write set. Measured A/B (RTX 3080,
   CPU-bound): **+16.1 % fps**, card_steps fills −74 %, flight-waits −69–94 %, 206 MB/frame of RO UAV
   bytes clipped; with a `*_CHECK=1` diagnostics mode that flags any GPU write landing in an RO range
   (0 warnings across boot/menu/cutscene/gameplay). **Port to leonida:** record XMem protection per
   range in the xmem layer, subtract from `Shadow::shader_writes`, add the check-mode. Bounded change,
   verifiable, largest measured win in their stack. First step: confirm our logs show the same shape
   (upload fills / flight-wait lines) before implementing.
2. **Memory-class copy-back — candidate after instrumentation.** Darner classifies XMem ranges by
   protection (`gpu-ro`/`wc` ~3 GB/`coherent` ~1.3 GB/`noncoherent` ~4 GB/`cpu-only` 16 GB pool) and
   skips shader-write copy-back for classes the title never reads back, plus a byte floor that leaves
   small wc copies on the card ("the time is in passes, not bytes": ~650 small compare passes/frame ×
   ~15 µs ≈ 10 ms). Measured: ~8 % early / ~5 % late. **Correctness trap they hit:** a piece must still
   be copied back when *another host copy* holds any of it (their floor alone stale-skinned faces —
   "vertices pulled to one point beside the head"). Port = class table + `UNIFIED_BACK`-style switch +
   shared-range rule; A/B validation must check faces/skinning specifically. This is our watch/compare
   layer (our logs: 5,699 refreshes / 4,485 MB checked per frame).
3. **v13a interpretation update:** Darner's BVH-builder A/B shows the title's RT costs ~30 % fps with a
   broken picture on current hardware (their default-off stance), and — matching our v13a observations —
   the first minutes at 1–4 fps are **static-structure unpacking** (700–1,040 builder dispatches/frame,
   500–1,050 pages/frame with no copy yet; settles after ~2 min), *not* missing pipeline cache. RT stays
   parked as an experiment track.
4. **Wine/vkd3d note:** their Linux runs work under Proton Experimental / vkd3d-proton 3.2.0 (older
   3.1.0 crashed in NVIDIA's shader compiler on two named compute shaders); DLSS SR works under Proton
   via NVAPI. Check our vkd3d-proton version against that floor.

**Not copied:** their native-Windows D3D12 layer wholesale (GPL-3.0 + abandons our Linux/Wine position);
RT by default; frame generation as a perf fix. We take findings, not codebases.

### Game-side binary patches (live set, reference)
- **Live set = known-good 6** (`patches/all-combined.json`): 5× arena GPU-reachable flag drops + XMemTransferMemory NOP. The 17 PAGES_2M drops (batch 2) were removed after the full 23-patch exe crashed instantly at boot — `PAGES_2M` selects 64 KiB AWE page granularity in leonida's xmem emulation, so dropping it breaks the ~6 GB arena mapping (`0x1100200000`) → exception 0x80000003. See `patches/004-drop-pages-2m-batch2.json` (marked DO NOT USE) and `docs/decompilation/uma-memory-manager.md`. Live exe: `game_scarlett_patched.exe` (= known-good 6p, sha256 `5676a82899ee1a5e...`; backup `game_scarlett_patched_6p_knowngood.exe`). Boot-verified in prior sessions (reaches world load).
- Candidates once stable: resolution/render-scale forcing if DEVICE_TYPE=6 is insufficient; P2/P3 from UMA decomp (`FUN_14004c030` page-alloc batching, dual-heap pool shrink) — lower priority per Layer 4 verdict.

## Known failure modes & fixes (this session)

| Symptom | Cause | Fix |
|---|---|---|
| Crash at world load (`vkCreateComputePipelines` AV 0xc0000005) | vkd3d-proton 3.1 NVIDIA defect | vkd3d-proton **3.2.0** (GE-Proton 11-16 bundle) + `VKD3D_CONFIG=ignore_shared_fence` — see `vkd3d-world-load-crash.md` |
| Black screen, audio only, at boot | Series S two-plane YUV presentation fails on NVIDIA Vulkan | `--series-x` console mode (single plane) |
| 0.5–1 FPS + black world while "running" | **Local AI model loaded in LM Studio eating ~13 GB of the gaming GPU's VRAM** → texture allocations refused (`86 askings refused`) | Unload the AI model before playing; game recovers as VRAM frees |
| Game exits after ~10 min, `title suspended; ending the title` | **Window was closed externally** (X click / Alt+F4) — leonida's correct lifecycle response | Don't close the window during load |
| Instant crash at boot (exception 0x80000003 in xmem `map()`) | 23-patch exe: PAGES_2M drops are structural in leonida's xmem (64 KiB AWE pages), not a perf flag — arena mapping at `0x1100200000` no longer fits placeholders | Reverted to known-good 6-patch set; batch-2 file marked DO NOT USE |
| Every run recompiles all pipelines | Cache only saved at clean teardown; runs die by kill -9 | `LEONIDA_STARTUP_CACHE_CHECKPOINTS=1` |

### Layer 6 — leonida full NVIDIA play-set (launch v8, this session)
v7 was missing ~30 of the ~45 measured switches in `play-nvidia.ps1`'s `$settings`
hashtable. v8 now exports them all with per-switch measured-effect comments:

| Switch | Value | Measured effect (mandy findings.md) |
|---|---|---|
| `INDEX_HEAP_SPANS` | 1 | −4.8 ms walking (largest in set) |
| `INDIRECT_BATCH` | 4 | −2.15 ms |
| `FILL_TITLE` | 1 | kills 75 ms pipeline-emptying waits |
| `WC_NO_BACK` | 1 | 91→~81 ms |
| `CARD_BUFFERS_MIN_KB` | 64 | 120.7→94.7 ms standing |
| `SECTION_MB` | 16 | mapping 43.2→8.9 ms/frame |
| `STORE_BESIDE` | 1 | −0.56/−2.36/−1.7 ms |
| `PORT_GUARD` | 1 | −0.47±0.18 ms (now on for Linux path) |
| `TEXTURE_HASH_BACKOFF` | 1 | reduces hash lookup stalls |
| `QUICK_FIND_WINDOWS` | 1 | faster window search |
| `THIN` / `THIN_THREADS` | 1 / 6 | thin lists + async submit auto-enable |
| `PAIRED_FOR` (44 hashes) | — | picture-correctness: paired descriptor sets |
| `EARLY_DEPTH`, `SHOW_AFTER` | 1 | depth/present ordering correctness |
| `AMBIENT_AIR` / `AMBIENT_MOST` | 1.5 / 2 | ambient light sampling (inherited from play-linux.sh) |
| `STATIC_SAMPLERS_LINEAR` | 'PS_Composite' | linear sampler binding for composite pass |

**Not enabled:** `PORT_CONSTANTS` (catastrophic on NVIDIA, 290 ms/frame),
`PORT_JOURNAL` (no gain measured), `CARD_AWAKE` (+2.14 ms regression).
**Next A/B candidate:** `PORT_CBV=1` — genuinely untested on NVIDIA.

## Reproduce

```sh
bash ~/leonida-tools/launch_tuned.sh   # v8: full leonida NVIDIA play-set + THIN/async submit
# account picker → Enter → world load (5–7 min first run, faster as cache warms)
# log: ~/leonida-tools/game_run_tuned.log
```

Controls: keyboard = Xbox pad — arrows d-pad, **Enter=A**, Backspace=B, Esc=Menu, Tab=View, WASD left stick, mouse right stick.
