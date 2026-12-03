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

echo "=== Tuned Launch ==="
echo "GPU: RTX 5060 Ti (16 GB VRAM)"
echo "Texture budget: ${LEONIDA_TEXTURE_BUDGET_MB} MB in VRAM"
echo "Spare card: ${LEONIDA_SPARE_CARD_MB} MB"
echo "Texture keep mode: ${LEONIDA_TEXTURE_KEEP}"
echo "Upload ahead: ${LEONIDA_UPLOAD_AHEAD}"
echo "====================="

cd /home/cj/tools/mandy/scripts
GAME="${1:-/home/cj/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
LOG="/home/cj/leonida-tools/game_run_tuned.log"

nohup ./play-linux.sh "$GAME" > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
