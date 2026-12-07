#!/bin/sh
# v11c = v10 + LEONIDA_SUBMIT_SENDER=1  (SINGLE VARIABLE — A/B against v10)
#
# Why: prepared submissions are sent by a thread of their own (host.rs send_late),
# so the SUBMITTING THREAD — where our ~340 ms/frame kernel asks run — prepares
# the next submission meanwhile. Upstream measured 2026-12-02 (Series S, RTX 4070
# Laptop, Core Ultra 7, walking): frame median -0.79 +/-1.81 / -1.96 +/-1.27 ms
# of ~34-36; submitting thread -1.27/-2.47 ms.
# Single-variable verified in our base: relay is on by default (shadow.rs, stage 2),
# late_stage()=3 with LATE_WAIT unset, RELAY_COPY=1 already set -> all of
# SUBMIT_SENDER's prerequisites (relay_exact && relay_copy) hold in v10.
export LEONIDA_SUBMIT_SENDER=1
export LEONIDA_LOG="$HOME/leonida-tools/game_run_v11c_submit_sender.log"
echo "=== v11c: v10 + SUBMIT_SENDER=1 (single variable) ==="
exec bash "$HOME/leonida-tools/launch_tuned.sh" "$@"
