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
