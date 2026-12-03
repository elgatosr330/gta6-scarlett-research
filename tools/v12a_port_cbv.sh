#!/bin/sh
# v12a = v10 + LEONIDA_PORT_CBV=1  (SINGLE VARIABLE — A/B against v10)
#
# Why: renderer port #5 — constant buffers read by the card in place instead of
# being copied. The ONLY renderer port never measured on NVIDIA; AMD fork claims
# -4.7 ms (~22k fills). Independent of the watch/ask path, so it can be tested
# at any point in the queue. Off by default in our base (port_cbv.rs:5).
export LEONIDA_PORT_CBV=1
export LEONIDA_LOG="$HOME/leonida-tools/game_run_v12a_port_cbv.log"
echo "=== v12a: v10 + PORT_CBV=1 (single variable) ==="
exec bash "$HOME/leonida-tools/launch_tuned.sh" "$@"
