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

### Layer 4 — CPU-side per-frame overhead (leonida side — NOW THE PRIMARY TARGET)
Log signature: `preparing per frame, the submitting thread: ~41 ms asking the write watch ... ~216 ms in the lists' steps (refreshes ~167 ms ...)`. This is leonida's title-memory write tracking + GPU copy refresh — the structural cost of emulating unified memory on a discrete PC.
- Knobs already maxed: COPY_SCOPED, JOIN_COPIES, WIDE_MERGE, AHEAD_SPLIT, TEXTURE_NO_WAIT, SHADOW_GPU/JOIN (v6).
- **Decompilation verdict** (`docs/decompilation/uma-memory-manager.md`): the game's XMem/UMA arenas are built once at startup and never touched per-frame — with the known-good 6-patch set in effect, the steady-state shadow cost is driven by leonida's D3D12 write tracking, not by unified-memory arena emulation. Further game-binary patching of XMem paths has diminishing returns.
- **New lever found in leonida source** (`runtime/shims/d3d12_vulkan_device.cpp:22832`): `LEONIDA_REFRESH_PER_FRAME`. Default 0 runs the full refresh pass (writeback + mirror + shadows + flush + textures) on **every one of the ~24 submissions per frame**; =1 does it only on the first submission after each present. Source-documented tradeoff: affected regions read up to a frame stale — "wrong pixels, nothing the title waits for". **Enabled in launch v7.**
- Second-round knobs (same stale-data class, test one at a time if FPS is still low): `LEONIDA_REFRESH_MAPPED_TEXTURES=0` (skip mapped-texture page refresh on read), `LEONIDA_TEXTURE_PAGE_CHECK=0` (skip page-validity check before texture reads). Both in `launch_tuned.sh` as commented options.
- **2026-12-02 finding — leonida already ships the "UMA renderer port" patches this plan was aiming to (re)build** (see [project-whiplash-and-similar.md](project-whiplash-and-similar.md)): five `LEONIDA_PORT_*` switches, ported with GPL attribution from the AMD `VIctory-Belobug-AMD`/`VIctory-7900XTX` lineage, sit off-by-default in `leonida-gpu`. Per leonida's own `docs/findings.md` A/B log on an NVIDIA rig: `PORT_DESCRIPTORS` is a small proven win (already inherited via `play-linux.sh`'s own default, **nothing for us to change**); `PORT_GUARD` is a small proven win but is **only set in the Windows `play-nvidia.ps1` profile**, not in our Linux launch path — a candidate to add to `launch_tuned.sh`; `PORT_CBV` is untested (neither proven nor disproven) on NVIDIA; `PORT_CONSTANTS` is a **confirmed regression** (290 ms/frame) on NVIDIA despite being free on the AMD dev rig it was built for — do not enable it here without first A/B-measuring it on our own card. None of this has been applied yet (found during a pure-research pass); Layer 4's next concrete action is to A/B `PORT_GUARD` and `PORT_CBV` on our RTX 5060 Ti the way leonida's own log does.

### Layer 5 — Binary patches (game side)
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

## Reproduce

```sh
bash /home/cj/leonida-tools/launch_tuned.sh   # v7: + REFRESH_PER_FRAME=1
# account picker → Enter → world load (5–7 min first run, faster as cache warms)
# log: /home/cj/leonida-tools/game_run_tuned.log
```

Controls: keyboard = Xbox pad — arrows d-pad, **Enter=A**, Backspace=B, Esc=Menu, Tab=View, WASD left stick, mouse right stick.
