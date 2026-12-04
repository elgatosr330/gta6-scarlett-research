#!/bin/bash
# Layer 5 bucket-3 classification helper: swap in/out the indirect-clamp
# diagnostic leonida (logs "indirect clamp fail" lines, rate-limited).
# usage: diag_indirect.sh on|off [scripts-dir]   (default: ~/tools/mandy/scripts)
S="${2:-$HOME/tools/mandy/scripts}"
case "${1:-}" in
  on)
    [ -f "$S/leonida.exe.bak-v10" ] || cp -p "$S/leonida.exe" "$S/leonida.exe.bak-v10"
    cp -p "$S/leonida-diag-indirect.exe" "$S/leonida.exe"
    echo "diag binary deployed: $(sha256sum "$S/leonida.exe" | cut -c1-16)"
    ;;
  off)
    [ -f "$S/leonida.exe.bak-v10" ] || { echo "no backup to restore"; exit 1; }
    cp -p "$S/leonida.exe.bak-v10" "$S/leonida.exe"
    echo "Port #8 binary restored: $(sha256sum "$S/leonida.exe" | cut -c1-16)"
    ;;
  *) echo "usage: diag_indirect.sh on|off [scripts-dir]"; exit 1;;
esac
