#!/usr/bin/env bash
# Catalog every RPF9 archive in a GTA VI (Scarlett) package with forge9.
#
# Usage:
#   catalog.sh --leak DIR --forge9 BIN --out DIR [--data DIR] [--dict FILE] [ARCHIVE...]
#
#   --leak DIR     root of the game package (contains *.rpf and pack/)
#   --forge9 BIN   path to a forge9 binary (https://github.com/nineforge0/forge9, MIT)
#   --out DIR      where catalog_<name>.json / .err files are written (created if missing)
#   --data DIR     dir holding keys.bin + tables.bin for forge9 (default: $FORGE9_DATA)
#   --dict FILE    name dictionary '<h32-hex> <name>' per line (default: $FORGE9_DICT;
#                  regenerate with tools/make_name_dict.py — see data/README.md)
#   ARCHIVE...     optional relative paths to catalog instead of scanning everything
#
# Notes:
# - Selector-9 archives (e.g. audio.rpf in v1.0.2.1) FAIL under forge9's single-chain
#   header model; use tools/rpf9_decrypt.py for those. Failures are logged, not fatal.
# - Big catalogs (levels.rpf ~119 MB JSON) take minutes and real disk space.
set -u

LEAK="" FORGE9_BIN="" OUT="" DATA="${FORGE9_DATA:-}" DICT="${FORGE9_DICT:-}"
ARCHIVES=()

while [ $# -gt 0 ]; do
  case "$1" in
    --leak)   LEAK="$2"; shift 2 ;;
    --forge9) FORGE9_BIN="$2"; shift 2 ;;
    --out)    OUT="$2"; shift 2 ;;
    --data)   DATA="$2"; shift 2 ;;
    --dict)   DICT="$2"; shift 2 ;;
    -h|--help) grep '^# ' "$0" | sed 's/^# //'; exit 0 ;;
    *)        ARCHIVES+=("$1"); shift ;;
  esac
done

[ -n "$LEAK" ] && [ -d "$LEAK" ] || { echo "error: --leak DIR required (package root)" >&2; exit 2; }
[ -n "$FORGE9_BIN" ] && [ -x "$FORGE9_BIN" ] || { echo "error: --forge9 BIN required (executable)" >&2; exit 2; }
[ -n "$OUT" ] || { echo "error: --out DIR required" >&2; exit 2; }
mkdir -p "$OUT"

LOG="$OUT/catalog_run.log"
: > "$LOG"

run_one() {
  local rel="$1" name base rc sz
  base=$(basename "$rel")
  name="${base%.rpf}"
  echo "$(date +%T) START $name" >> "$LOG"
  "$FORGE9_BIN" catalog --json "$LEAK/$rel" > "$OUT/catalog_$name.json" 2> "$OUT/catalog_$name.err"
  rc=$?
  sz=$(wc -c < "$OUT/catalog_$name.json")
  echo "$(date +%T) DONE $name exit=$rc bytes=$sz" >> "$LOG"
}

if [ ${#ARCHIVES[@]} -gt 0 ]; then
  for rel in "${ARCHIVES[@]}"; do run_one "$rel"; done
else
  # top-level archives
  while IFS= read -r p; do
    run_one "${p#$LEAK/}"
  done < <(find "$LEAK" -maxdepth 1 -name '*.rpf' | sort)
  # nested pack archives (if present)
  if [ -d "$LEAK/pack" ]; then
    while IFS= read -r p; do
      run_one "${p#$LEAK/}"
    done < <(find "$LEAK/pack" -name '*.rpf' | sort)
  fi
fi

echo "$(date +%T) ALL DONE" >> "$LOG"
echo "log: $LOG"
tail -n 5 "$LOG"
