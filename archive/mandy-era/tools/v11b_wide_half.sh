#!/bin/sh
# v11b = v10 + LEONIDA_WIDE_HALF=1  (SINGLE VARIABLE — A/B against v10)
#
# Why: fallback lever for the unguarded pool. If Port #8's A/B shows kernel
# watch counts barely moved, the remaining asks are hole-heavy ranges that
# can't be guarded; WIDE_HALF doubles the ask-helper threads (shadow.rs
# helpers_for: cores/4 -> cores/2, clamped 2..12) so wall time drops.
# On this box: 5 helper+submit threads at default -> 9 with WIDE_HALF.
export LEONIDA_WIDE_HALF=1
export LEONIDA_LOG="$HOME/leonida-tools/game_run_v11b_wide_half.log"
echo "=== v11b: v10 + WIDE_HALF=1 (single variable) ==="
exec bash "$HOME/leonida-tools/launch_tuned.sh" "$@"
