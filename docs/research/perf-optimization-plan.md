# GTA VI on Discrete GPU PC — Performance Optimization Plan

Status: **working prototype achieved** (2026-12-03). Game boots → account picker → world load → intro cutscene with audio + UI. Target: break the 1–5 FPS barrier of first runs toward playable frame rates.

## Current state (measured)

| Metric | Value | Source |
|---|---|---|
| Frame time in intro | 190–320 ms (≈3–5 fps) | leonida log, `frame account per frame` |
| GPU utilization during frames | **0–61% — GPU idle ~185 ms of every ~190 ms frame** | `the card's clock per frame`, nvidia-smi |
| VRAM used at world load | 14.4 / 16 GB (by design: 10 GB texture budget + windows) | nvidia-smi |
| Pipeline cache persistence | **NONE — every run recompiles ~1,400+ pipelines** | no `pipeline_cache*.bin` beside exe; all runs died by kill -9/window close before teardown save |
| One-time compile cost (community ref) | 763 graphics + 619 compute pipelines for one night scene ≈ 45 min of vkCreate*Pipeline | mandy docs, RTX 3060 Wine report (#2464) |

**Verdict: the bottleneck is CPU-side runtime work + one-time pipeline compilation, not GPU power.** The 5060 Ti sits idle waiting for leonida's per-frame memory-tracking/refresh path.

## Optimization layers (in attack order)

### Layer 1 — Make compiles persist (biggest repeat-run win)
- `LEONIDA_STARTUP_CACHE_CHECKPOINTS=1` (added in launch v5): snapshots the session pipeline cache in-flight every ≤120 s, so killed runs keep their compiles. Files land beside `leonida.exe`: `pipeline_cache.session.bin`, `pipeline_cache.heavy.bin`, per-compute journal `pipeline_cache.d/cs-<hash>.bin`.
- Expectation: each subsequent world load skips previously compiled pipelines; first run pays full cost, later runs converge.
- Known NVIDIA driver quirk (documented for **RTX 5060 Ti**, driver 610.88): large seed caches stop growing → hits come only from the driver's own disk cache. Remedy if we hit it: keep seeds small / rely on session file only (`pipeline_cache.bin` absent).

### Layer 2 — NVIDIA device profile (launch v4, verified stable)
- `LEONIDA_SUBMIT_ASYNC=4` — replay + vkQueueSubmit leave the title's thread (our old `LEONIDA_ASYNC_SUBMIT` var was a dead name; this is the real one).
- `LEONIDA_DEVICE_TYPE=6` — game believes it is Series S → lower internal resolution than the Series X default. Independent of leonida's `--series-x` presentation mode (that one fixes two-plane YUV black screen on NVIDIA).
- `LEONIDA_FRAME_PACING=1`, `LEONIDA_PRESENT_NO_TEAR=1`, `LEONIDA_MAP_READBACK=1`, `LEONIDA_SERIAL_BIG_COMPILES=0` — documented NVIDIA present/compile profile.
- `LEONIDA_COMPILE_THREADS=16`, `LEONIDA_COMPILE_HEAVY_MAX=14` — parallel big-pipeline builds on our 16-core CPU.
- `LEONIDA_STRAY_RO_HEAL=1` — stray read-only page writes heal instead of crashing after 32 hits.

### Layer 3 — VRAM budget (launch v1–v3, kept)
- `LEONIDA_TEXTURE_BUDGET_MB=10000`, `SPARE_CARD_MB=2048`, `CARD_WINDOWS_MB=2048`, `WINDOWS_BAR_MB=4096` (BAR1 fully mapped), `UPLOAD_AHEAD=1`, `SCRATCH_CARD=1`, `TEXTURE_NO_WAIT=1`, `JOIN_COPIES=1`, `WIDE_MERGE=1`, `AHEAD_SPLIT=1`.
- RT off: `LEONIDA_SKIP_PIPELINES` with 1,034 ray-tracing pipeline hashes (saves 60–91 ms/frame per mandy measurements; nothing ray-traced is visible in the picture anyway).

### Layer 4 — CPU-side per-frame overhead (next research target)
Log signature: `preparing per frame, the submitting thread: ~41 ms asking the write watch ... ~216 ms in the lists' steps (refreshes ~167 ms ...)`. This is leonida's title-memory write tracking + GPU copy refresh — the structural cost of emulating unified memory on a discrete PC.
- Knobs already maxed: COPY_SCOPED, JOIN_COPIES, WIDE_MERGE, AHEAD_SPLIT, TEXTURE_NO_WAIT.
- Open questions for decompilation/patching work: which title code paths generate the highest write-watch traffic (shadow copies of 2,134 MB/frame in 368 ranges per log), and whether unified-memory assumptions (e.g., zero-copy CPU↔GPU access patterns) can be patched to reduce tracked writes.

### Layer 5 — Binary patches (game side)
- Patches applied so far: 7 (see `patches/` notes) — display/input related, confirmed not causing crashes.
- Candidates once stable: resolution/render-scale forcing if DEVICE_TYPE=6 is insufficient; disabling console-only features that cost PC cycles; reducing shadow/shader variant counts.

## Known failure modes & fixes (this session)

| Symptom | Cause | Fix |
|---|---|---|
| Crash at world load (`vkCreateComputePipelines` AV 0xc0000005) | vkd3d-proton 3.1 NVIDIA defect | vkd3d-proton **3.2.0** (GE-Proton 11-16 bundle) + `VKD3D_CONFIG=ignore_shared_fence` — see `vkd3d-world-load-crash.md` |
| Black screen, audio only, at boot | Series S two-plane YUV presentation fails on NVIDIA Vulkan | `--series-x` console mode (single plane) |
| 0.5–1 FPS + black world while "running" | **Local AI model loaded in LM Studio eating ~13 GB of the gaming GPU's VRAM** → texture allocations refused (`86 askings refused`) | Unload the AI model before playing; game recovers as VRAM frees |
| Game exits after ~10 min, `title suspended; ending the title` | **Window was closed externally** (X click / Alt+F4) — leonida's correct lifecycle response | Don't close the window during load |
| Every run recompiles all pipelines | Cache only saved at clean teardown; runs die by kill -9 | `LEONIDA_STARTUP_CACHE_CHECKPOINTS=1` |

## Reproduce

```sh
bash /home/cj/leonida-tools/launch_tuned.sh   # v5: everything above
# account picker → Enter → world load (5–7 min first run, faster as cache warms)
# log: /home/cj/leonida-tools/game_run_tuned.log
```

Controls: keyboard = Xbox pad — arrows d-pad, **Enter=A**, Backspace=B, Esc=Menu, Tab=View, WASD left stick, mouse right stick.
