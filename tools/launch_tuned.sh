#!/bin/bash
# Tuned launch for GTA 6 on discrete GPU (RTX 5060 Ti, 16 GB VRAM)
# Key optimization: increase texture budget so more textures stay in fast VRAM
# instead of being streamed from system RAM over PCIe.

export PATH="/home/cj/leonida-tools/binwrap:$PATH"
export WINEDLLOVERRIDES=dxgi=n

# === VRAM Budget Tuning ===
# Default leonida behavior: evicts textures when card usage > 88% of reported budget (~1.6 GB)
# With 16 GB GPU, we can afford to keep much more in VRAM.
# This is the key UMA→discrete optimization: keep textures on the GPU where they belong.
export LEONIDA_TEXTURE_BUDGET_MB=10000   # Allow up to 10 GB of textures in VRAM (was effectively ~1.4 GB)

# Keep textures longer before evicting (default is aggressive under pressure)
export LEONIDA_TEXTURE_KEEP=1            # Use the "keep" rule: 600s idle timeout when < 88% used

# Spare card memory for staging buffers (default: budget/16 clamped to [SPARE_CARD_MOST, 1 GiB])
export LEONIDA_SPARE_CARD_MB=2048        # 2 GB spare for staging/upload buffers

# === Upload-Ahead (PCIe bottleneck mitigation) ===
# Pre-uploads textures on a separate copy queue BEFORE the frame that needs them.
# Without this: texture is read → detiled → copied in the same frame it's first used,
#   causing a visible stall while PCIe transfers the data.
# With this: a worker thread reads/detiles/copies as soon as the texture pass makes it,
#   so by the time the render list needs it, it's already in VRAM.
# Limits: 96 MB max in flight, batches of 16 MB / 64 textures per submission.
export LEONIDA_UPLOAD_AHEAD=1

# === Card Scratch Memory (per-frame constant buffers, job tables) ===
# Without this: ~23,000 constant buffers/frame (9 MB) + job tables live in system RAM,
#   GPU reads them over PCIe every frame. On Xbox this is unified memory (free).
# With this: CPU writes directly to VRAM via resizable BAR (GPU_UPLOAD heap).
# Default: only on when DXGI reports >= 9 GiB budget. Wine reports ~1.6 GB, so we force it.
# Measured: -0.9 to -1.7 ms/frame on RTX 4060 Ti 16 GB.
export LEONIDA_SCRATCH_CARD=1

# === Card Buffer Threshold (which title buffers get VRAM copies) ===
# default_card_limits_mb() uses DXGI budget to pick the tier:
#   <= 12 GiB: min 16 MB, max 512 MB  ← We're stuck here (Wine reports ~1.6 GB)
#   > 12 GiB:  min 4 MB,  max 2048 MB ← What our 16 GB GPU should get
#   >= 20 GiB: min 1 MB,  max 8192 MB
# LEONIDA_CARD_BUFFERS_MB=1536 (already set above) fixes the max.
# This fixes the min: buffers >= 4 MB get VRAM copies (was 16 MB).
export LEONIDA_CARD_BUFFERS_MIN_MB=4

echo "=== Tuned Launch ==="
echo "GPU: RTX 5060 Ti (16 GB VRAM)"
echo "Texture budget: ${LEONIDA_TEXTURE_BUDGET_MB} MB in VRAM"
echo "Spare card: ${LEONIDA_SPARE_CARD_MB} MB"
echo "Texture keep mode: ${LEONIDA_TEXTURE_KEEP}"
echo "Upload ahead: ${LEONIDA_UPLOAD_AHEAD}"
echo "Scratch card: ${LEONIDA_SCRATCH_CARD}"
echo "Card buffers min: ${LEONIDA_CARD_BUFFERS_MIN_MB} MB"
echo "====================="

cd /home/cj/tools/mandy/scripts
GAME="${1:-/home/cj/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
LOG="/home/cj/leonida-tools/game_run_tuned.log"

nohup ./play-linux.sh "$GAME" > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
