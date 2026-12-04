# Leonida Env Var Quick Wins (No Rebuild Needed)

**Date:** 2026-12-04  
**Context:** Game runs at ~5-6 FPS (170-180 ms/frame) with world visible post-d3dcompiler fix.

## Already Enabled (confirmed in launch_tuned.sh)

| Var | Effect |
|-----|--------|
| `LEONIDA_WRITE_SKIP` (default ON) | Skips snapshotting buffer ranges shaders only read. Saves ~0.77s/frame of snapshot+compare work |
| `LEONIDA_TEXTURE_BUDGET_MB=10000` | 10 GB texture budget in VRAM |
| `LEONIDA_UPLOAD_AHEAD=1` | Pre-uploads textures before frame needs them |
| `LEONIDA_PIPELINE_WORKERS=16` | 16 pipeline compilation threads |

## Candidates for A/B Testing (safe, no rebuild)

### 1. `LEONIDA_UNWATCHED_FRAMES=4` (HIGH PRIORITY)

**What:** Controls refresh frequency for memory that is NOT write-watched. Default=1 (every frame).  
**Current cost:** ~30 ms/frame (per source comment in draw.rs)  
**Risk:** Stale geometry data for up to 3 frames. At 5 FPS this is ~600ms of potential staleness.  
**Expected gain:** ~25-30 ms/frame → potentially 7-8 FPS  
**Test:** Set `LEONIDA_UNWATCHED_FRAMES=4`, run intro cutscene, check for visual popping/artifacts.

### 2. `LEONIDA_THIN=1` (MEDIUM PRIORITY, higher risk)

**What:** Enables "thin" command list mode — calls are recorded rather than executed inline, allowing concurrent recording threads and async submission.  
**Risk:** Architectural change; could introduce race conditions or ordering bugs. Marked `live: false` (needs restart).  
**Expected gain:** Unknown — potentially significant if CPU-bound on command encoding.  
**Test:** Only after #1 is characterized. Watch for crashes or visual glitches.

### 3. `LEONIDA_BURY_LAG=32` (LOW PRIORITY)

**What:** Controls how many frames of lag to "bury" before dropping waited submissions. Default: 64 (or 16 if RAM-limited).  
**Risk:** Dropping GPU work could cause visual pop-in.  
**Expected gain:** Minor — only helps if there's a backlog building up.

## NOT Safe Without More Info

| Var | Why Not |
|-----|---------|
| `LEONIDA_PORT_CONSTANTS` | Confirmed 290 ms/frame regression on NVIDIA |
| `LEONIDA_SHADOW_GPU=1` | Moves shadow work to GPU but untested on this setup |
| `LEONIDA_ASYNC_SUBMIT` | Auto-enabled with THIN; don't set independently |

## Recommended Test Order (when owner is available)

1. Baseline: current launch_tuned.sh, 30s intro cutscene, record log
2. + `LEONIDA_UNWATCHED_FRAMES=4`: same conditions, compare FPS + visual quality
3. If #2 positive: try `=8` for more aggressive savings
4. + `LEONIDA_THIN=1`: only if stable after #2/#3

## Connection to CPU-Only-No-Watch Patch

The `LEONIDA_UNWATCHED_FRAMES` var addresses the SYMPTOM (refreshing unwatched memory too often).  
The CPU-only-no-watch patch addresses the CAUSE (CPU-only regions being watched at all).  
Together they should eliminate most of the 414 ms/frame watch time + 30 ms/frame unwatched refresh.
