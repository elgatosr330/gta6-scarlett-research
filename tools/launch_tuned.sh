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

# === Windows in VRAM: two complementary mechanisms ===
# CARD_WINDOWS_MB: GPU reads vertex/index/constant data from VRAM (saves per-draw PCIe fetch)
#   Default 0 = every draw fetches over bus. Windows are ~2/3 of shared PC memory.
#   CPU side stays in RAM; only changed dwords upload before each submission.
export LEONIDA_CARD_WINDOWS_MB=2048

# WINDOWS_BAR_MB: CPU writes title memory directly into VRAM via resizable BAR (no copy)
# Requires BAR1 fully mapped (ours is 16 GB). Measured: 36→32 ms/frame by mandy team.
export LEONIDA_WINDOWS_BAR_MB=4096

# === Async submission: leonida's thread prepares GPU work, not the game's render thread ===
# Saves ~58 ms/frame of queue::execute from the title's render thread. Requires RELAY (we have 2).
export LEONIDA_ASYNC_SUBMIT=1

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

# === Copy-back elision: skip PCIe copy-back for GPU-only buffers ===
# Saves 31-38 ms/frame on submitting thread. Safe: sticky demotion if CPU reads detected.
export LEONIDA_COPYBACK_ELIDE=1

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
echo "Card windows: ${LEONIDA_CARD_WINDOWS_MB} MB | Windows BAR: ${LEONIDA_WINDOWS_BAR_MB} MB"
echo "RT off: $([ -n "$LEONIDA_SKIP_PIPELINES" ] && echo 'YES ('$(echo "$LEONIDA_SKIP_PIPELINES" | tr ',' '\n' | wc -l)' shaders)' || echo 'NO')"
echo "========================="

cd /home/cj/tools/mandy/scripts
GAME="${1:-/home/cj/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
LOG="/home/cj/leonida-tools/game_run_tuned.log"

nohup ./play-linux.sh "$GAME" > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
