#!/usr/bin/env python3
"""Regenerate the RPF9 name dictionary for GTA VI (Scarlett) v1.0.2.1.

The dictionary maps 32-bit entry-name hashes to names, one line each:

    <h32-hex> <name>

Hashes are **case-sensitive joaat** — this build does NOT lowercase before
hashing (verified against ground-truth pairs harvested from the build, e.g.
`heightContentMode -> 0x001098c1`). See docs/formats/rpf9-name-hashes.md for
the full hash spec and verification notes.

Name source: this dictionary is built from a *harvested-names* file — names
extracted from the game's own archive payloads, not strings in the executable.
The v1.0.2.1 reference dictionary (1,016,449 entries) was generated from
`ArchiveItems.txt` (1,016,567 lines) published by the community repository
ahmed605/GTA6-StringsDatabase (https://github.com/ahmed605/GTA6-StringsDatabase).

Usage:
  make_name_dict.py NAMES_FILE [-o dict.txt] [--with-h64 h64cache.json]

With --with-h64, also writes the 64-bit hash -> name map used by
tools/rpf9_decrypt.py (the native MurmurHash3 x64-128 variant; ~57 MB for the
full v1.0.2.1 dictionary). rpf9_decrypt.py builds this cache lazily if absent,
so pre-generating it just saves a first-run pass.

Deduplication: first occurrence of each hash wins. Output is sorted by hash.
Names containing internal spaces are skipped — the v1.0.2.1 reference
dictionary was generated that way (7 such lines in ArchiveItems.txt), and
this script reproduces it byte-for-byte:

    $ make_name_dict.py ArchiveItems.txt -o gta6_dict.txt
    # -> 1,016,449 entries; diff against the reference dictionary is empty.
"""
import argparse
import json
import sys
import time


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


def _rotl(x, r): return ((x << r) | (x >> (64 - r))) & 0xFFFFFFFFFFFFFFFF

def hash64_name(data: bytes) -> int:
    """Native MurmurHash3 x64-128 variant used by this build's RPF9 h64 names.

    Differs from standard MurmurHash3 in three ways (verified 418/418 against
    common.rpf labels): per-byte normalization (A-Z -> a-z, backslash -> slash)
    applied inside word construction; non-standard tail mixing; length XOR uses
    only the low byte of the length. See docs/formats/rpf9-name-hashes.md."""
    C1 = 0x87c3_7b91_1142_53d5; C2 = 0x4cf5_ad43_2745_937f
    def mix1(v):
        v = (v * C1) & 0xFFFFFFFFFFFFFFFF; v = _rotl(v, 31)
        return (v * C2) & 0xFFFFFFFFFFFFFFFF
    def mix2(v):
        v = (v * C2) & 0xFFFFFFFFFFFFFFFF; v = _rotl(v, 33)
        return (v * C1) & 0xFFFFFFFFFFFFFFFF
    def norm(b):
        if 65 <= b <= 90: return b + 32
        if b == 92: return 47
        return b
    def word(bs):
        v = 0
        for i, b in enumerate(bs):
            v |= norm(b) << (i * 8)
        return v & 0xFFFFFFFFFFFFFFFF
    def fmix(v):
        v ^= v >> 33; v = (v * 0xff51_afd7_ed55_8ccd) & 0xFFFFFFFFFFFFFFFF
        v ^= v >> 33; v = (v * 0xc4ce_b9fe_1a85_ec53) & 0xFFFFFFFFFFFFFFFF
        return v ^ (v >> 33)
    nul = data.find(b"\0")
    if nul >= 0: data = data[:nul]
    h1 = 0; h2 = 0
    nblocks = len(data) // 16
    for i in range(nblocks):
        chunk = data[i*16:i*16+16]
        h1 ^= mix1(word(chunk[:8]))
        h1 = (_rotl(h1, 27) + h2) & 0xFFFFFFFFFFFFFFFF
        h1 = (h1 * 5 + 0x52dce729) & 0xFFFFFFFFFFFFFFFF
        h2 ^= mix2(word(chunk[8:]))
        h2 = (_rotl(h2, 31) + h1) & 0xFFFFFFFFFFFFFFFF
        h2 = (h2 * 5 + 0x38495ab5) & 0xFFFFFFFFFFFFFFFF
    tail = data[nblocks*16:]
    if len(tail) > 8:
        h2 ^= mix2(word(tail[8:]))
    if tail:
        h1 ^= mix1(word(tail[:min(8, len(tail))]))
    length = len(data) & 0xFF
    h1 ^= length; h2 ^= length
    h1 = (h1 + h2) & 0xFFFFFFFFFFFFFFFF
    h2 = (h2 + h1) & 0xFFFFFFFFFFFFFFFF
    return (fmix(h1) + fmix(h2)) & 0xFFFFFFFFFFFFFFFF


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", help="harvested-names file, one name per line")
    ap.add_argument("-o", "--out", default=None, help="dictionary output (default: <names>.dict.txt)")
    ap.add_argument("--with-h64", metavar="PATH", default=None,
                    help="also write the h64->name JSON cache to PATH")
    args = ap.parse_args()

    out_path = args.out or (args.names + ".dict.txt")
    t0 = time.time()
    seen = set()
    written = 0
    skipped = 0
    with open(args.names, "r", errors="replace") as fin, \
         open(out_path, "w") as fout:
        rows = []
        for line in fin:
            name = line.rstrip("\n").rstrip("\r")
            if not name or " " in name:
                skipped += 1
                continue
            h = joaat(name)
            if h in seen:
                continue
            seen.add(h)
            rows.append((h, name))
        for h, name in sorted(rows):
            fout.write(f"{h:08x} {name}\n")
            written += 1

    print(f"unique hashes written: {written}, lines skipped (blank or contain spaces): {skipped}")
    print(f"-> {out_path} in {time.time()-t0:.1f}s")

    if args.with_h64:
        t1 = time.time()
        m64 = {}
        with open(out_path, "r", errors="replace") as f:
            for line in f:
                parts = line.split(" ", 1)
                if len(parts) == 2:
                    m64[hash64_name(parts[1].strip().encode())] = parts[1].strip()
        with open(args.with_h64, "w") as f:
            json.dump({hex(k): v for k, v in m64.items()}, f)
        print(f"h64 cache ({len(m64)} entries) -> {args.with_h64} in {time.time()-t1:.1f}s")


if __name__ == "__main__":
    main()
