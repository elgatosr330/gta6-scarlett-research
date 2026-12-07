#!/usr/bin/env bash
# Build the hash<TAB>name table that LARP_SHADER_NAMES wants, so larp's
# per-zone card-time report (LARP_CARD_TIMES) labels programs by name
# instead of by hash.
#
# Two sources, both larp's own public tree -- no game content:
#
#   1. shaders/replace/<hash>.<stage>.hlsl, whose first line reads
#        // <hash>, <stage>: <Name>. <prose describing the program>
#      These cover the programs larp actually replaces, which is the set the
#      card-time report is most often asked about. Names here are NOT always
#      stage-prefixed (RTShadowTrace32TemporalHQ_Tiled, RaytraceVBuffer_*),
#      so the pattern must not require CS_/PS_/VS_.
#
#   2. the Rust sources, where replacement and ray-query tables carry the
#      console compiler's program names beside their hashes.
#
# Source 1 wins on conflict: it is the program's own header.
#
# The table is written OUTSIDE this repo on purpose -- it is derived data,
# so regenerate it rather than commit it.
#
# Usage: tools/shader-names.sh [larp-checkout] [output]
set -euo pipefail

SRC="${1:-$HOME/tools/CNF-larp}"
OUT="${2:-$HOME/.local/share/larp/shader-names.tsv}"

[[ -d "$SRC" ]] || { printf 'error: no larp checkout at %s\n' "$SRC" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")"

tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT

# 1. HLSL headers (authoritative).
if [[ -d "$SRC/shaders/replace" ]]; then
  for f in "$SRC"/shaders/replace/*.hlsl; do
    [[ -e "$f" ]] || continue
    head -1 "$f" | sed -nE 's|^//[[:space:]]*([0-9a-f]{16}),[[:space:]]*[a-z]+:[[:space:]]*([A-Za-z0-9_]+).*|\1\t\2|p'
  done >> "$tmp"
fi
hlsl=$(wc -l < "$tmp")

# 2. Rust sources (fills in programs that are never replaced).
grep -rhoE "[0-9a-f]{16}.{0,60}(CS|PS|VS|GS|HS|DS|MS|AS|RT)_[A-Za-z0-9_]+" \
     --include=*.rs "$SRC/crates" "$SRC/apps" 2>/dev/null \
  | sed -E 's/^([0-9a-f]{16}).*((CS|PS|VS|GS|HS|DS|MS|AS|RT)_[A-Za-z0-9_]+)$/\1\t\2/' >> "$tmp"

# One name per hash, first occurrence wins, so the HLSL headers take priority.
awk -F'\t' 'NF==2 && !seen[$1]++' "$tmp" | sort > "$OUT"

printf 'wrote %s\n' "$OUT"
printf '  %s programs (%s from HLSL headers, rest from Rust sources)\n' \
  "$(wc -l < "$OUT")" "$hlsl"
printf 'larp needs a WINE path -- larp.exe is a Windows process:\n'
printf '  LARP_SHADER_NAMES=Z:%s\n' "$(printf '%s' "$OUT" | tr '/' '\\')"
