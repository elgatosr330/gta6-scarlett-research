#!/bin/sh
# v11a = v10 + LEONIDA_PORT_JOURNAL=1  (SINGLE VARIABLE — A/B against v10)
#
# Why: renderer port #7. Upstream re-measured 2026-12-02 with the full port
# stack (RTX 4070 Laptop, Core Ultra 7): frame median -1.43 +/- 1.96 /
# -1.38 +/- 1.29 ms of ~37-38; submitting thread -1.29/-0.79 ms. Our v8
# "no gain" note cited their retracted pre-port six-core data — superseded.
# Off by default in our base (port_journal.rs:2).
export LEONIDA_PORT_JOURNAL=1
export LEONIDA_LOG="$HOME/leonida-tools/game_run_v11a_port_journal.log"
echo "=== v11a: v10 + PORT_JOURNAL=1 (single variable) ==="
exec bash "$HOME/leonida-tools/launch_tuned.sh" "$@"
