#!/usr/bin/env bash
# Build the hash<TAB>name table that LARP_SHADER_NAMES wants, so larp's
# per-zone card-time report (LARP_CARD_TIMES) labels programs by name
# instead of by hash.
#
# The pairs are mined from larp's own Rust sources, where the replacement
# tables carry the console compiler's program names in comments and string
# literals. Nothing here is game content: it is larp's public source.
#
# The table is written OUTSIDE this repo on purpose -- it is derived data,
# regenerate it rather than commit it.
#
# Usage: tools/shader-names.sh [larp-checkout] [output]
set -euo pipefail

SRC="${1:-$HOME/tools/CNF-larp}"
OUT="${2:-$HOME/.local/share/larp/shader-names.tsv}"

[[ -d "$SRC" ]] || { printf 'error: no larp checkout at %s\n' "$SRC" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")"

# A 16-hex program hash followed, within 60 characters, by a stage-prefixed
# name. Deduplicated by hash: a hash appearing with several names keeps the
# first, so the table stays one name per program.
grep -rhoE "[0-9a-f]{16}.{0,60}(CS|PS|VS|GS|HS|DS|MS|AS|RT)_[A-Za-z0-9_]+" \
     --include=*.rs "$SRC/crates" "$SRC/apps" 2>/dev/null \
  | sed -E 's/^([0-9a-f]{16}).*((CS|PS|VS|GS|HS|DS|MS|AS|RT)_[A-Za-z0-9_]+)$/\1\t\2/' \
  | sort -u \
  | awk -F'\t' '!seen[$1]++' \
  > "$OUT"

printf 'wrote %s (%s programs)\n' "$OUT" "$(wc -l < "$OUT")"
printf 'point larp at it with:\n  LARP_SHADER_NAMES=%s\n' "$OUT"
