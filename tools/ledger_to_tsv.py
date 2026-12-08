#!/usr/bin/env python3
"""Generate docs/decompilation/named-symbols.tsv from the naming ledger.

The ledger (docs/decompilation/naming-ledger.md) is the single source of truth
for "what each address is". This script extracts every 4-column table row whose
first cell is a backticked address (`0x…` function or `DAT_…` global) into a
machine-readable TSV so contributors can:

  - apply the names in their own Ghidra project (see tools/ghidra_apply_names.py),
  - grep/join against their own decompilation output,
  - cross-reference larp/CNF hooks against named title functions.

Columns: address  name  kind  subsystem  purpose  confidence  source

DMCA-safe by construction: the ledger already contains only addresses, names,
one-line purposes, constants and API/import names — no decompiled source.

Usage:
  python3 tools/ledger_to_tsv.py [-o docs/decompilation/named-symbols.tsv]
"""
import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LEDGER = REPO / "docs" / "decompilation" / "naming-ledger.md"
DEFAULT_OUT = REPO / "docs" / "decompilation" / "named-symbols.tsv"

ADDR_RE = re.compile(r"^`((?:0x[0-9a-fA-F]+|DAT_[0-9a-fA-F]+))`$")


def tsv_escape(s: str) -> str:
    return s.replace("\t", " ").replace("\n", " ").strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-o", "--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    rows = []
    subsystem = ""
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(#{2,3})\s+(.*)$", line)
        if m:
            # "## Audio — APU / XAudio pump (observed, …)" -> keep the heading text
            subsystem = m.group(2).strip()
            continue
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        am = ADDR_RE.match(cells[0])
        if not am:
            continue  # header/separator/non-address row
        address, name_cell, purpose, conf = cells[0], cells[1], cells[2], cells[3]
        nm = re.match(r"^`([A-Za-z_][A-Za-z0-9_]*)`$", name_cell)
        if not nm:
            print(f"warn: address {address} has no clean backticked name: {name_cell!r}", file=sys.stderr)
            continue
        kind = "global" if am.group(1).startswith("DAT_") else "fn"
        rows.append((am.group(1), nm.group(1), kind, subsystem, purpose, conf, "naming-ledger.md"))

    # de-duplicate: first occurrence wins (ledger lists cross-system hubs once)
    seen = set()
    out_rows = []
    for r in rows:
        if r[0] in seen:
            continue
        seen.add(r[0])
        out_rows.append(r)

    args.out.write_text(
        "\t".join(["address", "name", "kind", "subsystem", "purpose", "confidence", "source"]) + "\n"
        + "".join("\t".join(tsv_escape(c) for c in r) + "\n" for r in out_rows),
        encoding="utf-8",
    )
    fns = sum(1 for r in out_rows if r[2] == "fn")
    globs = len(out_rows) - fns
    print(f"wrote {args.out}: {len(out_rows)} symbols ({fns} functions, {globs} globals)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
