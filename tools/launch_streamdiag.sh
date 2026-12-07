#!/bin/bash
# Streaming diagnostic -- find the request that never completes.
#
# WHAT WE KNOW (2026-12-07):
# After the opening cutscene the game sits at 45 fps, 17 draws, a black screen
# with advancing subtitles and a loading spinner that never clears.
#
#   * `dstorage: submit` froze at 1,558 submits; the last was commands=437.
#   * Completion is polled by the title: `is_complete(array, 0)` in a Sleep(1)
#     loop (dstorage.rs:499) -- that poll loop IS the spinner.
#   * Statuses complete STRICTLY IN ORDER (dstorage.rs:948-967): a status is
#     only released when no pending read and no running request has a lower
#     sequence number. So ONE stuck read blocks every status behind it, for
#     ever, with no error anywhere.
#
# So the question is which request is stuck, and why.
#
#   LEONIDA_DSTORAGE_TRACE=2 -- a line for every request (dstorage.rs:1055-58)
#   LEONIDA_DSTORAGE_LOG     -- the per-request stream log (R/S/P lines)
#
# Both are leonida's own instruments; neither needs a rebuild.
set -u
export LEONIDA_DSTORAGE_TRACE=2
# MUST live under a path the Flatpak sandbox mounts. binwrap/wine passes only
# --filesystem=/home/cj/Documents, /home/cj/tools/mandy/scripts and
# /home/cj/.local/share/leonida, so a path under ~/leonida-tools is invisible to
# the game and the log is silently never created. (Same trap as the Sleep(1)
# timer test on 2026-12-05.)
export LEONIDA_DSTORAGE_LOG="$HOME/.local/share/leonida/stream_log.tsv"
rm -f "$LEONIDA_DSTORAGE_LOG"
export PLAY_RUST_LOG="leonida_hle::modules::dstorage=debug,info"
export PLAY_LOG="$HOME/leonida-tools/game_run_streamdiag.log"
echo "=== streaming diagnostic (per-request trace) ==="
echo "  log        : $PLAY_LOG"
echo "  stream log : $LEONIDA_DSTORAGE_LOG"
echo "  Play to the spinner and leave it there ~30s."
echo "==============================================="
exec bash "$HOME/leonida-tools/play.sh" "$@"
