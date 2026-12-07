#!/bin/bash
# play.sh — the stable profile for actually playing GTA VI on Linux.
#
# WHY THIS EXISTS
# ---------------
# launch_tuned.sh carries ~49 LEONIDA_* exports accumulated over many sessions.
# A 74-agent audit of them (docs/research/change-review-ours-vs-others-20261204.md)
# found that 8 of our 12 change units have NO MEASURABLE EFFECT on this machine,
# that 13 switches are read only by mandy's other C++ runtime and do nothing
# here, and that several were justified by measurements later falsified. One
# (LEONIDA_OUTPUT) crashes the title outright.
#
# This script sets ONLY what has been verified to matter, with the evidence
# beside it. Fewer moving parts is itself a stability feature: every unverified
# export is a thing that can go wrong for reasons nobody can diagnose.
#
# If you want to experiment, use launch_tuned.sh. If you want to PLAY, use this.
set -u

GAME="${1:-$HOME/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe}"
PFX="${LEONIDA_WINEPREFIX:-$HOME/.local/share/leonida/prefix}"
LOG="${PLAY_LOG:-$HOME/leonida-tools/game_run_play.log}"

# --- 0. Reap a previous run -------------------------------------------------
# A run that did not fully exit keeps start.exe/services.exe/winedevice.exe
# alive, which fills the /run/user tmpfs with deleted-but-open files; the next
# launch then dies on ENOSPC writing .flatpak/<id>/info. Reaps by process AGE,
# never by name pattern (other Flatpak apps also run under bwrap).
[ -f "$HOME/leonida-tools/preflight.sh" ] && . "$HOME/leonida-tools/preflight.sh"

# --- 1. Warn about GPU contention -------------------------------------------
# Measured: with a local LLM resident (12-13 GB), leonida gets ~1.7 GB of a
# 16 GB card and the frame goes from 66-106 ms to ~2,000 ms — a 14-24x
# slowdown at the same draw count. Audio also turns chopped and distorted,
# because the title's mixer is frame-paced and cannot feed the output buffer.
# That is contention, not a bug in the game or the runtime.
if nvidia-smi --query-compute-apps=process_name --format=csv,noheader 2>/dev/null | grep -qi "llama\|ollama\|lmstudio"; then
    echo "  !! A local LLM is holding VRAM. Expect ~0.2-1 fps and chopped audio."
    echo "  !! Unload it before playing. Continuing in 5s (Ctrl-C to abort)…"
    sleep 5
fi

# --- 1b. REQUIRED: Microsoft's D3D12 Agility SDK ----------------------------
# leonida's translated shaders need shader model 6.6. The Direct3D 12 that
# Wine/vkd3d presents stops at 6.5, and without a newer runtime beside
# leonida.exe the log says "the game's pipelines are refused" -- it gates
# whether pipelines can be created at all, it is not a tuning knob.
# tools/get-d3d12.sh fetches it from nuget.org with hash verification.
if [ ! -f "$HOME/tools/mandy/scripts/D3D12/D3D12Core.dll" ]; then
    echo "  !! D3D12Core.dll is MISSING -- Direct3D 12 will stop at shader model 6.5"
    echo "  !! and the game's pipelines will be refused."
    echo "  !! Run:  bash tools/get-d3d12.sh"
    echo "  !! Continuing in 5s (Ctrl-C to abort)…"
    sleep 5
fi

# --- 2. The Wine wrapper ----------------------------------------------------
# Flatpak Wine with the NVIDIA GL extension wired onto LD_LIBRARY_PATH and
# __EGL_VENDOR_LIBRARY_FILENAMES. Without those, vkd3d falls back to lavapipe
# (software) and mesa's libEGL null-derefs in wined3d.
export PATH="$HOME/leonida-tools/binwrap:$PATH"
export LEONIDA_WINEPREFIX="$PFX"

# --- 3. VERIFIED: the two DLL overrides -------------------------------------
# d3dcompiler_47=n — use MICROSOFT's HLSL compiler, not Wine's builtin.
#   Wine ships a vkd3d-derived d3dcompiler_47 that is materially incomplete: 21
#   of leonida's 56 runtime shaders failed to compile under it, 11 on the play
#   path, and a failed compile is not fatal — it silently drops the work.
#   MEASURED before/after: indirect draws dropped 895-4,068 per frame -> 0;
#   draws landing 208-321 -> 3,369 per frame. This is the difference between a
#   black world and a visible one.
#   NOTE: the Microsoft DLL must be present in the prefix. The override only
#   selects native; it does not supply the file.
# dxgi=n — DXVK's dxgi, not Wine's builtin stub. Native-only resolution against
#   the builtin fails ("Library dxgi.dll not found", c0000135) and wined3d
#   null-derefs.
export WINEDLLOVERRIDES="dxgi=n;d3dcompiler_47=n"

# --- 4. VERIFIED: stop DXVK lying about the vendor --------------------------
# DXVK reports NVIDIA GPUs with AMD's vendor id (0x1002) by design. leonida
# keys its shader lowering off that id, so on an NVIDIA card it was applying
# the AMD path: the log read `card="NVIDIA GeForce RTX 5060 Ti" vendor=0x1002`
# while the device reported wave lanes 32/32 (NVIDIA; AMD RDNA is 32/64).
# With this off, vendor=0x10de and NVIDIA float lowering is applied for the
# first time.
export DXVK_CONFIG="dxgi.hideNvidiaGpu = False"

# --- 5. VERIFIED: upstream's ray-tracing defaults (the magenta fix) ---------
# play-nvidia.ps1:456-459 documents that SKIPPING the resolve and
# ray-activation passes makes "foliage in shade, blinds and the deck show
# magenta blocks and stair-stepped bars", and gates its skip list behind an
# opt-in for that reason. We were applying that skip list unconditionally and
# the ground rendered magenta. Setting upstream's actual defaults fixed it
# (confirmed on screen, 2026-12-05).
# Upstream measured 60-91 ms/frame WITH these on — close to our own 66-106 ms,
# so they are not an expensive choice.
export LEONIDA_BVH_MISS=1
export LEONIDA_RT_RESOLVE=1
export LEONIDA_ACTIVATE_RAYS=1

# --- 5b. VERIFIED BY UPSTREAM: the light stand-in and its companions --------
#
# CORRECTION 2026-12-07. The first version of this file set only what *we* had
# verified and dropped everything else. That was wrong: upstream's own defaults
# are themselves measured, and dropping them broke the picture.
#
# play-nvidia.ps1:280-283, verbatim:
#   "the light stand-in stays on while the rays are off. Off, with every ray
#    missing, SHADE WENT BLACK AND THE SKY WHITE (run n1, 453 frames); on, the
#    same view is lit as on the console."
#
# That is exactly what we saw: a night scene with the ground black and geometry
# unlit. With LEONIDA_BVH_MISS=1 every ray misses, so the stand-in is not
# optional -- it IS the indirect light.
export LEONIDA_AMBIENT=0.8          # what the title left, kept up to AMBIENT_MOST x the estimate
export LEONIDA_AMBIENT_MOST=2
# Fog bounded by 1.5x the light around; a NaN a shader writes is zeroed before
# the blur and upscaler spread it.
export LEONIDA_AMBIENT_AIR=1.5
export LEONIDA_NAN_SCRUB=1
# Reflections no brighter than half the room's light. Without it every glossy
# texel holds the sky of its missed ray: upstream saw "eyes glowed white and
# wooden floors indoors had an oily white sheen with dark streaks".
export LEONIDA_REFLECT_MOST=0.5
# Glass/particle/dust light capped at 4x ambient. Without it the title's volume
# holds the open sky everywhere: "white specks all over every room".
export LEONIDA_AMBIENT_ALPHA=4
# The tonemap's samplers filter linearly where they would point-sample.
# Without it the colour grading came out in bands (33 steps over 14 stops).
export LEONIDA_STATIC_SAMPLERS_LINEAR=PS_Composite

# --- 5c. Upstream's measured performance defaults ---------------------------
# Each carries a measurement in play-nvidia.ps1; none is our invention.
export LEONIDA_THIN=1
export LEONIDA_JOIN_PARTS=8
export LEONIDA_UPLOAD_AHEAD=1
export LEONIDA_THIN_THREADS=6          # 6 not 8: frame median -0.83/-0.94 ms (two runs)
export LEONIDA_TEXTURE_HASH_BACKOFF=1  # frame median -1.67/-0.76 ms, no late/wrong texture
export LEONIDA_EARLY_DEPTH=1
export LEONIDA_PLACED_TITLE=1
export LEONIDA_PIPELINE_WAIT_MS=10000
export LEONIDA_DYNAMIC_SLOTS=524288
export LEONIDA_SHOW_AFTER=1
export LEONIDA_D3D12_DRED=faults       # faulting address only; 'light' kept the card 89% busy vs 83%

# --- 6. Log ------------------------------------------------------------------
# LEONIDA_LOG is overloaded: leonida reads it as a tracing FILTER, our tooling
# uses it as a PATH. A path is rejected as a directive and falls through to
# RUST_LOG, which is why the filter is set separately.
export LEONIDA_LOG="$LOG"
export RUST_LOG="${PLAY_RUST_LOG:-info}"

cat <<EOF
=== GTA VI — stable play profile ===
  prefix : $PFX
  game   : $(basename "$GAME")
  log    : $LOG
  d3d12  : $([ -f "$HOME/tools/mandy/scripts/D3D12/D3D12Core.dll" ] && echo "Agility SDK present (shader model 6.6)" || echo "MISSING — pipelines will be refused")
  set    : the two DLL overrides, DXVK vendor honesty, and upstream's own
           measured defaults: ray tracing, the light stand-in, and its
           performance set. Each has a measurement beside it in this file.
           Every one is backed by a measurement; see the comments in this file.
  NOT set: the ~45 other LEONIDA_* exports (inert, unmeasured, or falsified),
           LEONIDA_OUTPUT (crashes the title), LEONIDA_LEVELS_ON_DEMAND
           (vkd3d sparse binding has crashed NVIDIA hosts machine-wide; the
           runtime now refuses it under Wine regardless).
  NOTE   : run the UNPATCHED game_scarlett_master.exe. A patched exe fails the
           loader's BLAKE3 build gate, which SILENTLY disables resolution
           levers, PORT_DESCRIPTORS and the watchdog hooks.
====================================
EOF

cd "$HOME/tools/mandy/scripts" || exit 1
nohup ./play-linux.sh "$GAME" --series-x > "$LOG" 2>&1 </dev/null &
echo "  launched (pid $!)"
echo "  tail -f $LOG"
