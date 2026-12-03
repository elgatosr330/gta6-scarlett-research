#!/bin/bash
# Tuned launch for GTA 6 on discrete GPU (RTX 5060 Ti, 16 GB VRAM)
# Key optimization: increase texture budget so more textures stay in fast VRAM
# instead of being streamed from system RAM over PCIe.
#
# Based on mandy/ProjectLeonida play-nvidia.ps1 "speed set" + our Wine DXGI fixes.

export PATH="$HOME/leonida-tools/binwrap:$PATH"
export WINEDLLOVERRIDES=dxgi=n

# === vkd3d-proton 3.2.x (from Proton 11.0 bundle; v3.1 crashed in vkCreateComputePipelines on NVIDIA at world load) ===
export VKD3D_CONFIG=ignore_shared_fence  # NVIDIA world-load workaround (xcl-dev/xcl#916, #2140)

# === Display + Input (critical for NVIDIA) ===
export LEONIDA_D3D12=vulkan              # Explicit Vulkan backend
export LEONIDA_KEYBOARD_PAD=always       # Keyboard acts as Xbox controller (player 1)
export LEONIDA_RUMBLE=0                  # No rumble overhead

# === VRAM Budget Tuning (Wine reports ~1.6 GB budget; GPU has 16 GB) ===
export LEONIDA_TEXTURE_BUDGET_MB=10000   # Allow up to 10 GB of textures in VRAM
export LEONIDA_TEXTURE_KEEP=1            # Keep textures: 600s idle timeout when < 88% used
export LEONIDA_SPARE_CARD_MB=2048        # 2 GB spare for staging/upload buffers

# === Upload-ahead + scratch (Wine budget tier-downgrade fixes) ===
export LEONIDA_UPLOAD_AHEAD=1            # Pre-upload textures on copy queue before frame needs them
export LEONIDA_SCRATCH_CARD=1            # Per-frame constant buffers in VRAM via resizable BAR

# NOTE: LEONIDA_CARD_BUFFERS_MIN_MB defaults to 1 in play-linux.sh (do NOT override with 4)
# NOTE: LEONIDA_CARD_BUFFERS_MB defaults to 1536 in play-linux.sh

# === Windows in VRAM: two complementary mechanisms ===
# CARD_WINDOWS_MB: GPU reads vertex/index/constant data from VRAM (saves per-draw PCIe fetch)
#   Default 0 = every draw fetches over bus. Windows are ~2/3 of shared PC memory.
#   CPU side stays in RAM; only changed dwords upload before each submission.
export LEONIDA_CARD_WINDOWS_MB=2048

# WINDOWS_BAR_MB: CPU writes title memory directly into VRAM via resizable BAR (no copy)
# Requires BAR1 fully mapped (ours is 16 GB). Measured: 36→32 ms/frame by mandy team.
export LEONIDA_WINDOWS_BAR_MB=4096

# === Async submission: leonida's worker threads do replay + vkQueueSubmit, not the game's thread ===
# v4 FIX: old name LEONIDA_ASYNC_SUBMIT was a dead var; real one is LEONIDA_SUBMIT_ASYNC (default 0).
# NVIDIA profile value from mandy docs (RTX 3060 Wine report): up to 4 batches queued per queue.
export LEONIDA_SUBMIT_ASYNC=4

# === NVIDIA device profile (from mandy docs: Linux/Wine/NVIDIA + Proton/NVIDIA reports) ===
# DEVICE_TYPE=6 = Series S: game renders at lower internal resolution than Series X default (7).
# Independent of --series-x presentation mode (that one fixes the two-plane YUV black screen).
export LEONIDA_DEVICE_TYPE=6
export LEONIDA_MAP_READBACK=1        # CPU reads of GPU targets see rendered texels (exposure stats)
export LEONIDA_FRAME_PACING=1        # device-owned frame interval slots 78-81 after first PresentX
export LEONIDA_PRESENT_NO_TEAR=1     # no-tear present path
export LEONIDA_SERIAL_BIG_COMPILES=0 # big pipelines compile side by side within budget, not serialized

# === Pipeline compile scaling (16-core CPU) ===
export LEONIDA_COMPILE_THREADS=16
export LEONIDA_COMPILE_HEAVY_MAX=14

# === Stability: heal stray read-only title pages instead of crashing after 32 hits ===
export LEONIDA_STRAY_RO_HEAL=1

# === Shadow copy offload: CPU spends ~2 GB/frame comparing buffer writes; move to GPU ===
# SHADOW_GPU: aliased slot-133 shadow pages copied on GPU via VK_EXT_external_memory_host
#   (NVIDIA supports it; unimportable pages fall back to CPU automatically)
# SHADOW_JOIN: contiguous copy pieces merge into one GPU region
# SHADOW_ALIAS_MS=5000: from the AMD profile in mandy docs — bounds alias re-copy frequency
export LEONIDA_SHADOW_GPU=1
export LEONIDA_SHADOW_JOIN=1
export LEONIDA_SHADOW_ALIAS_MS=5000

# === Pipeline cache checkpoints (CRITICAL for repeat-run speed) ===
# Caches are only saved at clean teardown; our runs die by kill -9 / window close,
# so every run recompiled ~1400+ pipelines from scratch. Checkpoints snapshot the
# session cache in-flight (max once/120s), so killed runs keep their compiles.
export LEONIDA_STARTUP_CACHE_CHECKPOINTS=1

# === Ahead split: record buffer views + textures in parallel threads ===
# Saves 8-13 ms/frame by not doing them sequentially.
export LEONIDA_AHEAD_SPLIT=1

# === Card reserve budgets: keep full buffer+window VRAM reservations ===
# Without this, CARD_WINDOWS_MB gets zeroed when textures fill the card.
export LEONIDA_CARD_RESERVE_BUDGETS=1

# === Texture no-wait: don't block texture reads on runtime remapping ===
# CRITICAL for gameplay: 150-360 refreshes/frame each waited for the mapping
# lock, causing 300-3708 ms frame stalls during world streaming.
export LEONIDA_TEXTURE_NO_WAIT=1

# === Join copies: merge consecutive buffer copies into one kernel call ===
# Saves ~19 ms/frame: 14,042 kernel calls/frame become far fewer.
export LEONIDA_JOIN_COPIES=1

# === Wide merge: 8-thread parallel buffer comparison/merge ===
# Speeds up CPU-side buffer landing with parallel threads.
export LEONIDA_WIDE_MERGE=1

# === Copy-back elision: DISABLED for now (testing without it) ===
# export LEONIDA_COPYBACK_ELIDE=1

# === Ray tracing off (saves 60-91 ms/frame per mandy measurements) ===
RT_HASHES_FILE="$HOME/tools/mandy/d3d12/scripts/rt_off_hashes.txt"
if [ -f "$RT_HASHES_FILE" ]; then
    export LEONIDA_SKIP_PIPELINES=$(cat "$RT_HASHES_FILE")
fi

echo "=== Tuned Launch (v4: NVIDIA profile + SUBMIT_ASYNC + Series-S device type) ==="
echo "GPU: RTX 5060 Ti (16 GB VRAM)"
echo "Texture budget: ${LEONIDA_TEXTURE_BUDGET_MB} MB in VRAM"
echo "Spare card: ${LEONIDA_SPARE_CARD_MB} MB"
echo "Upload ahead: ${LEONIDA_UPLOAD_AHEAD}"
echo "Scratch card: ${LEONIDA_SCRATCH_CARD}"
echo "Card windows: ${LEONIDA_CARD_WINDOWS_MB} MB | Windows BAR: ${LEONIDA_WINDOWS_BAR_MB} MB"
echo "RT off: $([ -n "$LEONIDA_SKIP_PIPELINES" ] && echo 'YES ('$(echo "$LEONIDA_SKIP_PIPELINES" | tr ',' '\n' | wc -l)' shaders)' || echo 'NO')"
echo "========================="

cd "$HOME/tools/mandy/scripts"
GAME="${1:-$HOME/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
LOG="$HOME/leonida-tools/game_run_tuned.log"

# --series-x: Series S mode uses two-plane YUV presentation that fails on NVIDIA Vulkan.
# Series X uses standard single-plane path that works on all GPUs.
nohup ./play-linux.sh "$GAME" --series-x > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
