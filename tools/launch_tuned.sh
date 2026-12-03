#!/bin/bash
# Tuned launch for GTA 6 on discrete GPU (RTX 5060 Ti, 16 GB VRAM)
# Key optimization: increase texture budget so more textures stay in fast VRAM
# instead of being streamed from system RAM over PCIe.
#
# Based on mandy/ProjectLeonida play-nvidia.ps1 "speed set" + our Wine DXGI fixes.

export PATH="/home/cj/leonida-tools/binwrap:$PATH"
export WINEDLLOVERRIDES=dxgi=n

# === VRAM Budget Tuning (Wine reports ~1.6 GB budget; GPU has 16 GB) ===
export LEONIDA_TEXTURE_BUDGET_MB=10000   # Allow up to 10 GB of textures in VRAM
export LEONIDA_TEXTURE_KEEP=1            # Keep textures: 600s idle timeout when < 88% used
export LEONIDA_SPARE_CARD_MB=2048        # 2 GB spare for staging/upload buffers

# === Upload-ahead + scratch (Wine budget tier-downgrade fixes) ===
export LEONIDA_UPLOAD_AHEAD=1            # Pre-upload textures on copy queue before frame needs them
export LEONIDA_SCRATCH_CARD=1            # Per-frame constant buffers in VRAM via resizable BAR

# NOTE: LEONIDA_CARD_BUFFERS_MIN_MB defaults to 1 in play-linux.sh (do NOT override with 4)
# NOTE: LEONIDA_CARD_BUFFERS_MB defaults to 1536 in play-linux.sh

# === Ray tracing off (saves 60-91 ms/frame per mandy measurements) ===
RT_HASHES_FILE="/home/cj/tools/mandy/d3d12/scripts/rt_off_hashes.txt"
if [ -f "$RT_HASHES_FILE" ]; then
    export LEONIDA_SKIP_PIPELINES=$(cat "$RT_HASHES_FILE")
fi

echo "=== Tuned Launch (v2) ==="
echo "GPU: RTX 5060 Ti (16 GB VRAM)"
echo "Texture budget: ${LEONIDA_TEXTURE_BUDGET_MB} MB in VRAM"
echo "Spare card: ${LEONIDA_SPARE_CARD_MB} MB"
echo "Upload ahead: ${LEONIDA_UPLOAD_AHEAD}"
echo "Scratch card: ${LEONIDA_SCRATCH_CARD}"
echo "RT off: $([ -n "$LEONIDA_SKIP_PIPELINES" ] && echo 'YES ('$(echo "$LEONIDA_SKIP_PIPELINES" | tr ',' '\n' | wc -l)' shaders)' || echo 'NO')"
echo "========================="

cd /home/cj/tools/mandy/scripts
GAME="${1:-/home/cj/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
LOG="/home/cj/leonida-tools/game_run_tuned.log"

nohup ./play-linux.sh "$GAME" > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
