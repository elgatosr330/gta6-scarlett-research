# Planned: settings launcher + ahead-of-time shader compilation

Requested 2026-12-04. Not started -- recorded so it is not lost.

## 1. A launcher that exposes the settings

Today the knobs live in three different places and none of them is discoverable:

| Where | What | Problem |
|---|---|---|
| `launch_tuned.sh` | ~67 `LEONIDA_*` exports | plain shell, no validation, 13 were silently inert |
| `settings.xml` | the title's own LOD/cull/shadow values | separate file, separate format, no link to the above |
| `WINEDLLOVERRIDES` / `DXVK_CONFIG` | load-bearing (`d3dcompiler_47=n`, `hideNvidiaGpu`) | not settings at all -- breaking them breaks rendering |

What the launcher should do, in rough priority:

- **Mark inert switches.** We have the list of 13 read only by mandy's C++
  `runtime/` tree and not by the Rust crates. A launcher that shows a switch
  without saying "this does nothing in this build" reproduces the bug that cost
  a session to find.
- **Protect the load-bearing ones.** `d3dcompiler_47=n` is the difference
  between a visible world and a black one. It belongs behind a confirmation,
  not in a list of tweakables.
- **Presets** mapping to measured runs, not guesses -- stock / tuned / diag.
- **Write `settings.xml` too**, so LOD and culling are in the same place as the
  env vars rather than a second hidden file.

Start as a TUI over the existing scripts, not a rewrite of them: the scripts
are the measured artifacts and should stay the source of truth.

## 2. Ahead-of-time shader compilation

**Why this is likely to pay off.** Evidence already in hand:

- 56 shaders are compiled *at runtime* through `d3dcompiler_47`. We found this
  the hard way: under Wine's incomplete builtin, 21 of the 56 failed and the
  world rendered black. So the runtime-compile path is real, hot, and on the
  critical path.
- The launcher reports `RT off: YES (1034 shaders)` -- a four-digit shader count
  going through pipeline creation.
- The measured frame cost is dominated by an 80 ms refresh path, which has not
  been attributed yet. Pipeline creation is a candidate contributor to the
  stutter component even if it is not the steady-state cost.

**What already exists and should be used before building anything.** DXVK and
vkd3d-proton both have a state cache that persists compiled pipelines across
runs. Check whether it is enabled and actually being written in our prefix
before writing a custom cache -- the fastest version of this feature may be a
config change plus a warm-up run, not new code.

Order of work:
1. Confirm whether a DXVK/vkd3d state cache is being written, and measure a
   cold vs warm second run. This is cheap and may settle it.
2. If the title's own 56 runtime shaders are still compiled per-run on top of
   that, look at caching their compiled blobs keyed by source hash.
3. Only then consider a precompile pass that walks the shader set at install
   time.

**Caveat to respect:** compiled shader blobs derived from the title are game
content. Per `CONTRIBUTING.md` they do not go in this repo -- the cache is a
local artifact, and only the method is documented here.


---

# Measured 2026-12-07: precompiling is right, and most of it already exists

Prompted by "pre-compiling shaders prior to loading will help with many bugs."
Measured on a live run; the instinct is correct, with one important split.

## The stall is real and large

```
recording per frame (112 frames): 1239 list calls 158.0 ms; 86.9 ms WAITING FOR PIPELINES
recording per frame (107 frames):   92 list calls   5.0 ms;  0.0 ms waiting for pipelines
```

**86.9 ms of one frame spent waiting for pipelines to be made**, against 0.0 ms
in neighbouring frames. That is the hitching, and it is exactly what
precompilation removes.

## What already exists in leonida

| artifact | size on this machine | what it is |
|---|---|---|
| `known-pipelines.bin` | 49 MB | every pipeline seen |
| `host-pipelines.bin` | 734 KB | the host pipeline library (`ID3D12PipelineLibrary1`) |
| `slow-pipelines.txt` | **4,191 keys** | pipelines that took **>= `SLOW_MS` = 1000 ms** to make |
| `early-pipelines.txt` | **2,143 keys** | the early-start list |

and two switches:

- `LEONIDA_EARLY_ALL=1` — *"every title pipeline is started at creation,
  requested before or not, so that the driver's own cache holds it for later
  runs"* (`library.rs:888`). This is the blunt form of the idea, already
  implemented and never used by us.
- the early list itself, consumed by `wanted_early()` and promoted in
  `make.rs:433`.

The driver layer is also already working: the Flatpak sandbox's NVIDIA cache is
**964 MB across 18 files with nothing rewritten in the last two hours** — warm,
being read rather than rebuilt.

## The gap, and the change made

`early-pipelines.txt` is written from pipelines **used** in an earlier run.
`slow-pipelines.txt` is written from pipelines **slow to make**. They are
separate, so a pipeline that is slow but which a given run never reached is
never started early and pays its full cost mid-play. On this machine that is a
**4,191 vs 2,143** gap.

`wanted_early()` now also returns true for any key in the slow map
(`patches/pipeline-early-slow.patch`). `LEONIDA_EARLY_SLOW=0` disables it. It is
deliberately narrower than `LEONIDA_EARLY_ALL=1`: that compiles everything at
creation and makes a cold run far slower, whereas this adds only keys already
measured slow at least once.

## The honest split: stalls yes, "bugs" mostly no

Precompiling fixes **stalls**. It does not fix the pipelines that are missing,
and conflating the two would waste a session. Measured this run:

| drop | per frame | cause | precompiling helps? |
|---|---|---|---|
| ray-tracing structure builder stage | **388** | *"a stage of the ray-tracing structure builder, **which is off**"* | **no** — intentional |
| `slot=0x218` | calls 3, 4, 8, 64, **512** | *"a pipeline creation method that is **not implemented**: the title goes without this pipeline"* | **no** — needs the method implemented |

The one way precompilation does help correctness: it moves failures from
mid-play (where a dropped pipeline silently becomes missing geometry) to load
time, where they are visible all at once. That is worth having, but it is
surfacing bugs, not fixing them.

## Also fixed this session, and bigger than either

The **D3D12 Agility SDK was missing entirely**, so Direct3D 12 stopped at shader
model 6.5 while the translated shaders need 6.6 — *"the game's pipelines are
refused."* Installing it changed the drop counts from spiking (253, 1302, 2053,
420 with 178/97/25/4 being made) to steady (344, 353, 324, 388 with **0 being
made**). See [PLAYING.md](../PLAYING.md); fetch with `tools/get-d3d12.sh`.


---

# Verified 2026-12-07: the slow-map promotion works

First clean-GPU run with the change, from the library's own save line:

```
host pipeline library saved bytes=993080 early=2144 made=1325 loaded=1121 started_early=3573
```

| figure | meaning |
|---|---|
| `early=2144` | keys read from `early-pipelines.txt` (the *used* list) |
| **`started_early=3573`** | pipelines actually started early |
| **difference: 1,429** | promoted by the new slow-map check — pipelines that previously compiled **on the play path** |
| `made=1325` | compiled this run |
| `loaded=1121` | served from the library (cache hits) |
| library file | 734 KB -> **993 KB** |

The on-screen overlay showed `SHADERS COMPILING: 1306 LEFT` at 60 fps during
load, i.e. the work is being done up front with a progress indicator instead of
as mid-play stalls. The recording lines through this run read
`0.0 ms waiting for pipelines`, against the `86.9 ms waiting for pipelines`
measured before the change.

## Instrumentation gap in the patch, worth fixing

The log line `title pipelines to start early pipelines=2144` counts **only** the
early file. The slow-map promotion happens inside `wanted_early()` and is not
counted there, so that line understates the real early set by the 1,429 above.
`started_early` is the figure to read; the "to start early" line should either
include the slow keys or say that it does not.

## The trade, stated plainly

This moves cost from play to load. The load screen now compiles ~1,400 more
pipelines than before. That is the intended bargain -- a longer load once, in
exchange for not stalling 86.9 ms in a frame during play -- but it is a trade,
not a free win, and anyone who prefers the old behaviour sets
`LEONIDA_EARLY_SLOW=0`.
