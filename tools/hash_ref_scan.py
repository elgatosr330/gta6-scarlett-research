#!/usr/bin/env python3
"""Scan the decompilation corpus for 32-bit RPF9 name-hash constants.

The title references archive resources by 32-bit joaat hashes (see
docs/formats/rpf9-name-hashes.md). Those hashes appear in the decompiled C as
hex immediates. This tool extracts every hex immediate from every <addr>.c,
checks it against the name dictionary, and reports which functions reference
known resource names.

Outputs:
  hash_refs.tsv        address  hash  name  n_occurrences
  hash_ref_funcs.tsv   address  n_distinct_hashes  sample_names

Usage:
  hash_ref_scan.py --corpus DIR --dict dict.txt [-o OUTDIR] [-j N]
"""
import argparse
import os
import re
import sys
from collections import defaultdict
from multiprocessing import Pool

HEX_RE = re.compile(rb"0[xX][0-9a-fA-F]{1,16}")


def load_dict(path):
    d = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split(" ", 1)
            if len(parts) != 2:
                continue
            h, name = parts
            if h not in d:  # first occurrence wins, matches make_name_dict
                d[h] = name
    return d


def scan_file(args):
    path, dictmap = args
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    hits = defaultdict(int)
    for m in HEX_RE.finditer(data):
        tok = m.group(0)[2:].decode("ascii", "replace").lower()
        # normalize: strip leading zeros, keep as 8-hex (or longer for u64)
        norm = tok.lstrip("0") or "0"
        if len(norm) <= 8:
            key = norm.zfill(8)
            name = dictmap.get(key)
            if name is not None:
                hits[key] += 1
    if not hits:
        return None
    addr = os.path.basename(path)[:-2]
    return addr, dict(hits)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--dict", required=True)
    ap.add_argument("-o", "--outdir", required=True)
    ap.add_argument("-j", type=int, default=14)
    args = ap.parse_args()

    dictmap = load_dict(args.dict)
    print(f"dictionary: {len(dictmap)} hashes", flush=True)

    files = []
    for e in os.listdir(args.corpus):
        if e.endswith(".c"):
            files.append((os.path.join(args.corpus, e), dictmap))
    print(f"corpus: {len(files)} files", flush=True)

    os.makedirs(args.outdir, exist_ok=True)
    refs_path = os.path.join(args.outdir, "hash_refs.tsv")
    funcs_path = os.path.join(args.outdir, "hash_ref_funcs.tsv")

    n_files_hit = 0
    n_refs = 0
    with open(refs_path, "w") as fr, open(funcs_path, "w") as ff:
        fr.write("# address\thash\tname\toccurrences\n")
        ff.write("# address\tn_distinct_hashes\tsample_names\n")
        with Pool(args.j) as pool:
            for res in pool.imap_unordered(scan_file, files, chunksize=256):
                if res is None:
                    continue
                addr, hits = res
                n_files_hit += 1
                n_refs += len(hits)
                samples = []
                for h, cnt in sorted(hits.items(), key=lambda kv: -kv[1]):
                    name = dictmap[h]
                    fr.write(f"0x{addr}\t0x{h}\t{name}\t{cnt}\n")
                    if len(samples) < 5:
                        samples.append(name)
                ff.write(f"0x{addr}\t{len(hits)}\t{'|'.join(samples)}\n")

    print(f"files with hash refs: {n_files_hit}", flush=True)
    print(f"total (func,hash) refs: {n_refs}", flush=True)
    print(f"wrote {refs_path}", flush=True)
    print(f"wrote {funcs_path}", flush=True)


if __name__ == "__main__":
    main()