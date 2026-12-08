#!/usr/bin/env python3
"""
shape_classify.py — structural shape classifier for the unnamed batch.

The hard batch (~220k functions) is leaf code: no strings, no imports, often
no calls. The only remaining signal is the *shape* of the decompiled body.
This tool normalizes every unnamed function body into an operation skeleton
(identifiers -> V, constants -> C, strings -> S, calls -> FUN/DAT kept as
kind markers), hashes it, and buckets functions by shape.

Outputs (into the corpus dir):
  _shape_buckets.tsv   bucket_hash, count, total_bytes, hotness, example, skeleton
  _shape_assign.tsv    addr, bucket_hash

Then `label` lets you attach human-readable names to buckets, which are
written back into naming_problems.tsv's subsystem column.

DMCA-safe: emits only hashes, counts, sizes and short skeletons.

Usage:
  python3 shape_classify.py classify --corpus "$D" --problems naming_problems.tsv [--jobs 14]
  python3 shape_classify.py report   --corpus "$D" [--top 40]
  python3 shape_classify.py label    --corpus "$D" --labels labels.tsv
"""

import argparse
import hashlib
import os
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

# --------------------------------------------------------------------------- #

FUN_RE = re.compile(r"\b(?:thunk_)?FUN_[0-9a-fA-F]{6,}\b")
DAT_RE = re.compile(r"\bDAT_[0-9a-fA-F]{6,}\b")
STR_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"')
NUM_RE = re.compile(r"\b(?:0[xX][0-9a-fA-F]+|\d+)\b")
IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")

# C keywords / type-ish tokens we keep (they carry shape meaning)
KEEP = {
    "if", "else", "while", "do", "for", "return", "switch", "case", "default",
    "break", "continue", "goto", "sizeof", "NULL", "true", "false",
    "void", "char", "short", "int", "long", "float", "double", "bool",
    "undefined1", "undefined2", "undefined4", "undefined8", "undefined",
    "ulonglong", "longlong", "ushort", "uint", "ulong", "byte", "word",
    "dword", "qword", "int8", "int16", "int32", "int64", "uint8", "uint16",
    "uint32", "uint64", "size_t", "var", "unaff", "param", "local", "stack",
    "extraout", "in", "r", "code", "undefined3", "undefined5", "undefined6",
    "undefined7", "error", "HACK",
}

# Ghidra emits compound-access helpers like auVar1._0_12_ ; normalize the
# trailing component suffix away.
COMPONENT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\._[0-9]+_[0-9]+_\b")


def normalize_body(text):
    """Return the operation skeleton of a decompiled function body."""
    # drop the header comment line(s)
    lines = text.splitlines()
    body = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("//"):
            continue
        body.append(s)
    src = "\n".join(body)

    # mask strings first so their contents don't leak into identifiers
    src = STR_RE.sub("S", src)
    # component access auVar1._0_12_ -> auVar1
    src = COMPONENT_RE.sub(r"\1", src)
    # calls: FUN_xxx -> FUN  (keep the fact that it is a call, drop identity)
    src = FUN_RE.sub("FUN", src)
    src = DAT_RE.sub("DAT", src)
    # numeric constants -> C
    src = NUM_RE.sub("C", src)
    # remaining identifiers -> V, except keywords
    def _id(m):
        w = m.group(0)
        return w if w in KEEP else "V"
    src = IDENT_RE.sub(_id, src)
    # collapse whitespace per line, drop empty lines
    out = []
    for ln in src.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if ln:
            out.append(ln)
    return "\n".join(out)


def shape_hash(skeleton):
    return hashlib.sha1(skeleton.encode("utf-8", "replace")).hexdigest()[:12]


# --------------------------------------------------------------------------- #

def _classify_one(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    base = os.path.basename(path)
    stem = base[:-2] if base.endswith(".c") else base
    if not re.fullmatch(r"[0-9a-fA-F]{6,16}", stem):
        return None
    skel = normalize_body(text)
    return (stem, shape_hash(skel), len(skel))


def load_dat_sigs(corpus):
    """addr -> data-reference signature, from the scan stage."""
    sigs = {}
    scan_path = os.path.join(corpus, "_scan.tsv")
    if not os.path.exists(scan_path):
        return sigs
    with open(scan_path, "r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            # scan row: entry, size, apis, strings, n_callees, n_data, callees, sig, dat_sig
            if len(parts) >= 9:
                sigs[parts[0]] = parts[8]
    return sigs


def cmd_classify(args):
    corpus = args.corpus
    problems_path = os.path.join(corpus, args.problems)
    unnamed = set()
    with open(problems_path, "r", encoding="utf-8") as fh:
        next(fh, None)
        for line in fh:
            addr = line.split("\t", 1)[0].strip()
            if addr:
                unnamed.add(addr)
    print(f"problem-log addresses: {len(unnamed)}", flush=True)

    files = []
    for addr in unnamed:
        p = os.path.join(corpus, addr + ".c")
        if os.path.exists(p):
            files.append(p)
    print(f"classifying {len(files)} bodies with {args.jobs} workers", flush=True)

    dat_sigs = load_dat_sigs(corpus)
    buckets = defaultdict(list)  # key -> [addr]
    n_done = 0

    def _collect(rec):
        nonlocal n_done
        if rec is None:
            return
        addr, h, n = rec
        # bucket key = shape + data-reference set: same shape AND same globals
        # touched => same generated family (e.g. accessors of one table)
        ds = dat_sigs.get(addr, "")
        key = h + (":" + ds if ds else "")
        buckets[key].append(addr)
        n_done += 1
        if n_done % 50000 == 0:
            print(f"  {n_done}/{len(files)}", flush=True)

    with Pool(args.jobs) as pool:
        for rec in pool.imap_unordered(_classify_one, files, chunksize=256):
            _collect(rec)

    pool.close()
    pool.join()

    # read skeletons for top buckets directly (cheap: 2000 files)
    top_hashes = sorted(buckets, key=lambda h: -len(buckets[h]))[:2000]
    skeletons = {}
    for h in top_hashes:
        p = os.path.join(corpus, buckets[h][0] + ".c")
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                skeletons[h] = normalize_body(fh.read())
        except OSError:
            skeletons[h] = ""

    # in-degree (hotness) from edges
    indeg = Counter()
    edges_path = os.path.join(corpus, "_edges.tsv")
    if os.path.exists(edges_path):
        with open(edges_path, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2:
                    indeg[parts[1]] += 1

    # sizes from scan
    sizes = {}
    scan_path = os.path.join(corpus, "_scan.tsv")
    if os.path.exists(scan_path):
        with open(scan_path, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2:
                    try:
                        sizes[parts[0]] = int(parts[1])
                    except ValueError:
                        pass

    # write assignment
    assign_path = os.path.join(corpus, "_shape_assign.tsv")
    with open(assign_path + ".tmp", "w", encoding="utf-8") as out:
        out.write("addr\tbucket\n")
        for h, addrs in buckets.items():
            for a in addrs:
                out.write(f"{a}\t{h}\n")
    os.replace(assign_path + ".tmp", assign_path)

    # write bucket summary
    buck_path = os.path.join(corpus, "_shape_buckets.tsv")
    rows = []
    for h, addrs in buckets.items():
        hot = sum(indeg.get(a, 0) for a in addrs)
        tot = sum(sizes.get(a, 0) for a in addrs)
        rows.append((h, len(addrs), tot, hot, addrs[0]))
    rows.sort(key=lambda r: (-r[3], -r[1]))
    # ensure skeletons exist for the hottest buckets too
    for h, cnt, tot, hot, ex in rows[:200]:
        if not skeletons.get(h):
            p = os.path.join(corpus, ex + ".c")
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    skeletons[h] = normalize_body(fh.read())
            except OSError:
                skeletons[h] = ""
    with open(buck_path + ".tmp", "w", encoding="utf-8") as out:
        out.write("bucket\tcount\ttotal_bytes\thotness\texample\tshape\n")
        for h, cnt, tot, hot, ex in rows:
            skel = (skeletons.get(h) or "").replace("\n", " ⏎ ")
            skel = skel[:300]
            out.write(f"{h}\t{cnt}\t{tot}\t{hot}\t{ex}\t{skel}\n")
    os.replace(buck_path + ".tmp", buck_path)

    print(f"done: {len(buckets)} distinct shapes over {sum(len(v) for v in buckets.values())} functions")
    print(f"wrote {assign_path} and {buck_path}")


def cmd_report(args):
    buck_path = os.path.join(args.corpus, "_shape_buckets.tsv")
    with open(buck_path, "r", encoding="utf-8") as fh:
        header = next(fh)
        rows = [line.rstrip("\n").split("\t") for line in fh]
    total = sum(int(r[1]) for r in rows)
    print(f"{len(rows)} distinct shapes, {total} functions")
    print(f"{'bucket':<14}{'count':>8}{'bytes':>12}{'hot':>10}  shape")
    for r in rows[: args.top]:
        print(f"{r[0]:<14}{r[1]:>8}{r[2]:>12}{r[3]:>10}  {r[5][:110]}")


def cmd_label(args):
    """Attach human names to shape buckets; rewrite naming_problems.tsv."""
    corpus = args.corpus
    labels = {}
    with open(args.labels, "r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2 and parts[0] and not parts[0].startswith("#"):
                labels[parts[0]] = parts[1]
    print(f"{len(labels)} bucket labels loaded")

    assign_path = os.path.join(corpus, "_shape_assign.tsv")
    addr2bucket = {}
    with open(assign_path, "r", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2:
                addr2bucket[parts[0]] = parts[1]

    prob_path = os.path.join(corpus, "naming_problems.tsv")
    tmp = prob_path + ".tmp"
    n_relabel = 0
    with open(prob_path, "r", encoding="utf-8") as fin, \
         open(tmp, "w", encoding="utf-8") as fout:
        for line in fin:
            parts = line.rstrip("\n").split("\t")
            if parts and parts[0] != "entry":
                b = addr2bucket.get(parts[0])
                if b and b in labels:
                    parts[1] = labels[b]
                    n_relabel += 1
            fout.write("\t".join(parts) + "\n")
    os.replace(tmp, prob_path)
    print(f"relabeled {n_relabel} problem rows")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--corpus", required=True)
    c.add_argument("--problems", default="naming_problems.tsv")
    c.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    r = sub.add_parser("report")
    r.add_argument("--corpus", required=True)
    r.add_argument("--top", type=int, default=40)
    l = sub.add_parser("label")
    l.add_argument("--corpus", required=True)
    l.add_argument("--labels", required=True)
    args = ap.parse_args()
    {"classify": cmd_classify, "report": cmd_report, "label": cmd_label}[args.cmd](args)


if __name__ == "__main__":
    main()