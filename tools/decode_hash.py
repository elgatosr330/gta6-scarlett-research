#!/usr/bin/env python3
"""RPF9 32-bit name-hash decoder for GTA VI (Scarlett) v1.0.2.1.

The title references archive resources by 32-bit case-sensitive Jenkins
one-at-a-time (joaat) hashes of their entry names (see
docs/formats/rpf9-name-hashes.md). Those hashes appear as instruction
immediates in the decompilation and are compared at runtime through the
lookup leaves at 0x14056ec70 / 0x14056f130.

This tool resolves hashes <-> names using a dictionary built by
tools/make_name_dict.py from the community ArchiveItems.txt list.

Usage:
  # hash -> name (one hash per line on stdin, or as args)
  decode_hash.py --dict dict.txt 0x6ce70741 0x39958261
  echo 0x6ce70741 | decode_hash.py --dict dict.txt -

  # name -> hash (verify a name hashes to what the binary embeds)
  decode_hash.py --dict dict.txt --reverse bodyblendin player

  # dump the full name -> hash table
  decode_hash.py --dict dict.txt --reverse --all-names > name2hash.tsv

Dictionary format: "<h32-hex> <name>" per line, sorted by hash, first
occurrence of each hash wins (matches make_name_dict.py).
"""
import argparse
import sys


def joaat(s: str) -> int:
    """Jenkins one-at-a-time, case-sensitive as-is (this build does not lowercase)."""
    h = 0
    for ch in s.encode("utf-8", "replace"):
        h = (h + ch) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + (h << 15)) & 0xFFFFFFFF
    return h


def load_dict(path):
    fwd = {}  # hash(hex8) -> name
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            h, _, name = line.partition(" ")
            if h and name and h not in fwd:
                fwd[h] = name
    return fwd


def main():
    ap = argparse.ArgumentParser(description="RPF9 32-bit joaat name-hash decoder")
    ap.add_argument("--dict", required=True,
                    help="dictionary file: '<h32-hex> <name>' per line")
    ap.add_argument("tokens", nargs="*",
                    help="hashes (0x-hex or bare) or names with --reverse; "
                         "reads stdin when omitted and stdin is not a tty")
    ap.add_argument("--reverse", action="store_true",
                    help="treat tokens as NAMES, print their joaat hashes")
    ap.add_argument("--all-names", action="store_true",
                    help="with --reverse: dump the full name->hash table")
    args = ap.parse_args()

    fwd = load_dict(args.dict)
    print(f"# dictionary: {len(fwd)} unique hashes", file=sys.stderr)

    if args.all_names and args.reverse:
        rev = {}
        for h, name in fwd.items():
            rev.setdefault(name, h)
        for name in sorted(rev):
            print(f"{rev[name]}\t{name}")
        return

    tokens = list(args.tokens)
    if not tokens:
        if sys.stdin.isatty():
            ap.error("no tokens given and stdin is a tty")
        tokens = [l.strip() for l in sys.stdin if l.strip()
                  and not l.startswith("#")]

    if args.reverse:
        for t in tokens:
            h = joaat(t)
            known = "in-dict" if f"{h:08x}" in fwd else "not-in-dict"
            print(f"0x{h:08x}\t{t}\t{known}")
    else:
        for t in tokens:
            key = t.strip().lower()
            if key.startswith("0x"):
                key = key[2:]
            key = key.lstrip("0") or "0"
            if len(key) <= 8:
                key = key.zfill(8)
            name = fwd.get(key)
            print(f"{t}\t{name if name is not None else '<unknown>'}")


if __name__ == "__main__":
    main()