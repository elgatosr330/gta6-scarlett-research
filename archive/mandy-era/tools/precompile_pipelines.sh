#!/bin/bash
# Precompile leonida's host pipelines AHEAD of a run (Layer 0 — the black-world fix).
#
# WHY: at world load the game issues ~680 draw calls/frame, but leonida compiles host
# pipelines on FIRST USE and drops every draw whose pipeline isn't ready (up to 973/frame),
# which is the 0.2-4 fps + black picture. `leonida warm` builds the known pipelines in
# isolated compiler processes first, so a normal run hits the driver's on-disk cache.
#
# PREREQUISITE: you must have done at least one normal run with LEONIDA_PIPELINE_BOOK=1
# (launch_tuned.sh v9 sets this by default) and played through the world once, so that
# cache/pipelines/known-pipelines.bin exists with a complete pipeline list.
#
# This script is RESUMABLE: it skips what warm-done.txt already records, so re-running it
# after an interruption continues where it stopped. Run it as many times as needed until
# it reports "0 to make".
#
# Usage:  bash ~/leonida-tools/precompile_pipelines.sh [JOBS]
#   JOBS defaults to two thirds of the logical cores (leonida's own default).

set -x
LEO="${LEONIDA_TOOLS_DIR:-$HOME/leonida-tools}"
export PATH="$LEO/binwrap:$PATH"
data=${XDG_DATA_HOME:-$HOME/.local/share}/leonida
export WINEPREFIX=$data/prefix
export WINEARCH=win64
export WINEDLLOVERRIDES="d3d12,d3d12core=n"
export LEONIDA_CACHE_DIR=$data/cache

PIPELIST="$data/cache/pipelines/known-pipelines.bin"
if [ ! -f "$PIPELIST" ]; then
    echo "No $PIPELIST yet."
    echo "First do ONE normal run with the world loaded (launch_tuned.sh v9 sets PIPELINE_BOOK=1),"
    echo "play through to the world, then quit. That writes the pipeline list this script needs."
    exit 1
fi

cd "${MANDY_SCRIPTS_DIR:-$HOME/tools/mandy/scripts}" || { echo "CD_FAIL"; exit 1; }
JOBS="${1:-}"
if [ -n "$JOBS" ]; then
    echo "=== START leonida warm --jobs $JOBS $(date) ==="
    wine leonida.exe warm --jobs "$JOBS" 2>&1
else
    echo "=== START leonida warm (default jobs) $(date) ==="
    wine leonida.exe warm 2>&1
fi
rc=$?
echo "=== warm exit=$rc $(date) ==="
echo "Re-run this script until it reports '0 to make', then launch the game normally:"
echo "  bash ~/leonida-tools/launch_tuned.sh"
