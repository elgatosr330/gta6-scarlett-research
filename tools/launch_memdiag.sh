#!/bin/bash
# Memory diagnostic: quantify the write-watch census in BYTES.
#
# docs/research/memory-utilization-from-decompile.md ranked the 17
# XMemVirtualAlloc sites by COUNT, because the decompiled sizes are symbolic
# (param_1, lVar1). xmem.rs:194-201 already logs size+kind+flags for every
# allocation with a null base -- which is all 17 of them -- so turning that on
# converts the census into a byte budget.
#
# Also surfaces the new predicate's own counters ("xmem: write watches
# established"), which say how many reservations were spared and why.
set -u

export RUST_LOG="\
leonida_hle::modules::xmem=debug,\
leonida_gpu::memory=info,\
info"

export LEONIDA_LOG="$HOME/leonida-tools/game_run_memdiag.log"

echo "=== memory diagnostic ==="
echo "  log : $LEONIDA_LOG"
echo "  Reads out: every XMemVirtualAlloc (size/kind/flags), and the"
echo "             watch census from the corrected predicate."
echo "  NOTE: just reach the world and quit -- this needs no particular scene."
echo "========================="

exec bash "$HOME/leonida-tools/launch_tuned.sh" "$@"
