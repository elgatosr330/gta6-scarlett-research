#!/usr/bin/env python3
"""Data-reference clustering for batch naming of the GTA VI decompilation.

Functions that reference the exact same set of data globals are likely doing
the same thing (e.g. lock-guarded accessors over one global). This tool groups
functions by their data-ref signature and reports the largest coherent clusters.

Input:  _data.tsv  (function_addr \t data_ref_addr, one ref per line)
        _names_all.tsv (entry \t name \t confidence \t tier \t evidence)

Output: cluster report — for each cluster of size >= MIN_SIZE:
        size, the data refs, how many members are already named, sample members.

Usage:
  data_ref_clusters.py --data _data.tsv --names _names_all.tsv [--min-size 2] [--top 50]
"""
import argparse
import sys
from collections import defaultdict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="_data.tsv path")
    ap.add_argument("--names", required=True, help="_names_all.tsv path")
    ap.add_argument("--min-size", type=int, default=2)
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--out", help="write full cluster TSV here")
    args = ap.parse_args()

    # function -> sorted set of data refs
    func_refs = defaultdict(set)
    with open(args.data) as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 2:
                continue
            func_refs[parts[0]].add(parts[1])

    # named functions
    named = set()
    with open(args.names) as f:
        header = f.readline()  # skip
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if parts:
                named.add(parts[0])

    # signature -> list of functions
    sig_funcs = defaultdict(list)
    for func, refs in func_refs.items():
        sig = tuple(sorted(refs))
        sig_funcs[sig].append(func)

    # clusters of size >= min_size
    clusters = [(sig, funcs) for sig, funcs in sig_funcs.items()
                if len(funcs) >= args.min_size]
    clusters.sort(key=lambda x: -len(x[1]))

    print(f"# {len(func_refs)} functions with data refs, "
          f"{len(named)} named, {len(clusters)} clusters >= {args.min_size}",
          file=sys.stderr)

    out = open(args.out, "w") if args.out else sys.stdout
    out.write("cluster_size\tdata_refs\tnamed_count\tunnamed_count\tsample_members\n")
    for sig, funcs in clusters[:args.top]:
        funcs_sorted = sorted(funcs)
        n_named = sum(1 for f in funcs if f in named)
        refs_str = ",".join(sig[:8])
        if len(sig) > 8:
            refs_str += f",...(+{len(sig)-8})"
        sample = ",".join(funcs_sorted[:5])
        out.write(f"{len(funcs)}\t{refs_str}\t{n_named}\t{len(funcs)-n_named}\t{sample}\n")
    if args.out:
        out.close()
        print(f"# wrote {len(clusters)} clusters to {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()