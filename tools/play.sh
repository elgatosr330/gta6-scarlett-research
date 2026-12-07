#!/bin/bash
# Play GTA VI on Linux — the current baseline.
#
# Runs the game through **larp** (LarpCity), a maintained Xbox Series -> PC
# compatibility layer with an official Linux/Proton build.
#
# This replaced our earlier mandy/leonida setup on 2026-12-07. The reason is
# architectural, not tuning: see docs/BASELINE.md. Short version -- the Xbox
# compiler inlines BVH structure walks into shaders; mandy either emulated them
# or made every ray miss (and faked the lighting), while larp pattern-matches
# those walks and replaces them with **native hardware ray queries**. Measured
# on this machine, same scene class: mandy 8-15 fps with ray tracing off,
# larp 24-27 fps with it on, at ~2,900 draws/frame.
set -u

LARP="${LARP_DIR:-$HOME/tools/larpcity/extracted/Larp}"
GAME="${1:-$HOME/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe}"

# winetricks and umu-run were installed here WITHOUT root; larp's setup.sh
# requires both on PATH.
export PATH="$HOME/leonida-tools/bin:$PATH"

[ -d "$LARP/linux" ] || { echo "larp not found at $LARP (set LARP_DIR)"; exit 1; }
[ -f "$GAME" ] || { echo "game exe not found: $GAME"; exit 1; }

cat <<INFO
=== GTA VI via larp (LarpCity) ===
  larp   : $LARP
  game   : $(basename "$GAME")
  config : ~/.config/larp/linux.env   (frame generation off; DLSS + Reflex on)
  saves  : ~/.local/share/larp        (NOT in the install folder)
  cache  : ~/.cache/larp              (pipelines; ~9 GB once warm)
  NOTE   : a first run after an update rebuilds the shader cache. That is
           slow (tens of minutes) and shows a "Compiling pipelines N / M"
           counter. It is not a hang. Later starts reuse the cache.
==================================
INFO

cd "$LARP/linux" || exit 1
exec ./run.sh "$GAME"
