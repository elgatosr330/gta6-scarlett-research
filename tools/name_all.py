#!/usr/bin/env python3
"""
name_all.py — full-corpus symbol naming pipeline for the GTA VI decompilation.

DMCA-safe by design: emits only addresses, sizes, degrees, inferred names and
short string *keywords* (never full decompiled source).

Stages:
  scan   Parallel-scan every <addr>.c in the corpus -> _scan.tsv
         (entry, size, apis, strings, n_callees, n_data)
  name   Apply naming tiers -> _names_all.tsv + _naming_problems.tsv
         Tier 1 (high)   import thunks: addr from import_table.txt -> imp__<dll>__<api>
         Tier 2 (high)   exact single-callee jump thunks        -> thunk__<target>
         Tier 3 (medium) functions calling exactly one import API -> wraps__<api>
         Tier 4 (medium) string-anchored                        -> str__<sanitized>
         Tier 5 (low)    high in-degree hubs                     -> hub__<addr>
         Everything else is logged to _naming_problems.tsv with its subsystem
         label and signals, to be solved in one batch later.
  report Summarise coverage per tier/subsystem -> stdout + _naming_report.md

Usage:
  python3 name_all.py scan  --corpus "$D" [--jobs 14]
  python3 name_all.py name  --corpus "$D" --imports "$D/../import_table.txt" \
        --edges "$D/_edges.tsv" --subsystems "$D/_subsystems.json"
  python3 name_all.py report --corpus "$D"
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

# --------------------------------------------------------------------------- #
# scan stage
# --------------------------------------------------------------------------- #

HEADER_RE = re.compile(r"//\s*function\s*@\s*([0-9a-fA-F]+)\s+size=(\d+)")
# NOTE: the leading boundary must NOT be \b — in `thunk_FUN_xxx` the char
# before FUN_ is `_` (a word char), so \b never fires and every thunk call
# site was silently dropped from the callee sets (169,309 occurrences).
# `PTR_FUN_xxx` is an address-of (data ref), not a call — excluded via the
# lookbehind. `PTR_thunk_FUN_xxx` still matches (21 occurrences, negligible).
FUN_REF_RE = re.compile(r"(?<!PTR_)(?:thunk_)?FUN_([0-9a-fA-F]{6,})\b")
DAT_REF_RE = re.compile(r"\bDAT_([0-9a-fA-F]{6,})\b")
STR_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"')

_api_re = None  # built in worker init from the import list


def _worker_init(import_names):
    global _api_re
    names = sorted(set(import_names), key=len, reverse=True)
    _api_re = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b")


def _scan_one(path):
    """Return a compact tuple for one .c file, or None on read failure."""
    base = os.path.basename(path)
    stem = base[:-2] if base.endswith(".c") else base
    try:
        if not re.fullmatch(r"[0-9a-fA-F]{6,16}", stem):
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None

    m = HEADER_RE.search(text[:400])
    size = int(m.group(2)) if m else -1

    apis = set()
    if _api_re is not None:
        apis.update(_api_re.findall(text))

    strings = set()
    for s in STR_RE.findall(text):
        s = s.strip()
        if 2 <= len(s) <= 64:
            strings.add(s)
        if len(strings) >= 8:
            break

    callees = set(FUN_REF_RE.findall(text))
    callees.discard(stem)  # the file's own definition line is not a callee
    datas = set(DAT_REF_RE.findall(text))
    n_data = len(datas)

    callees_s = "|".join(sorted(callees)) if len(callees) <= 2 else ""
    # full callee signature for structural clustering (cap at 24 to bound size)
    sig = "|".join(sorted(callees)) if 0 < len(callees) <= 24 else ""
    # data-reference signature (cap at 24)
    dat_sig = "|".join(sorted(datas)) if 0 < len(datas) <= 24 else ""
    return (stem, size, "|".join(sorted(apis)), "|".join(sorted(strings)),
            len(callees), n_data, callees_s, sig, dat_sig)


def cmd_scan(args):
    corpus = args.corpus
    files = sorted(
        os.path.join(corpus, f) for f in os.listdir(corpus)
        if f.endswith(".c") and len(f) > 4
    )
    print(f"scanning {len(files)} files with {args.jobs} workers", flush=True)

    import_names = load_import_names(args.imports) if args.imports else []
    api_names = [api for _, _, api in import_names]
    if api_names:
        print(f"import API names loaded: {len(api_names)}", flush=True)

    out_path = os.path.join(corpus, "_scan.tsv")
    tmp = out_path + ".tmp"
    n_ok = n_bad = 0
    with open(tmp, "w", encoding="utf-8") as out:
        with Pool(args.jobs, initializer=_worker_init,
                  initargs=(api_names,)) as pool:
            for i, rec in enumerate(pool.imap_unordered(_scan_one, files,
                                                        chunksize=256)):
                if rec is None:
                    n_bad += 1
                    continue
                (stem, size, apis, strings, n_callees, n_data,
                 callees_s, sig, dat_sig) = rec
                out.write(f"{stem}\t{size}\t{apis}\t{strings}\t"
                          f"{n_callees}\t{n_data}\t{callees_s}\t{sig}\t"
                          f"{dat_sig}\n")
                n_ok += 1
                if n_ok % 50000 == 0:
                    print(f"  {n_ok} scanned", flush=True)
    os.replace(tmp, out_path)
    print(f"done: {n_ok} records -> {out_path} ({n_bad} skipped)", flush=True)


# --------------------------------------------------------------------------- #
# import table
# --------------------------------------------------------------------------- #

IMPORT_HDR_RE = re.compile(r"^##\s+(\S+\.dll)\s*\(", re.IGNORECASE)
IMPORT_FN_RE = re.compile(r"^\s+0x([0-9a-fA-F]+)\s+(\S+)")


def load_import_names(path):
    """Return list of (addr, dll, api) triples parsed from import_table.txt."""
    out = []
    dll = None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = IMPORT_HDR_RE.match(line)
            if m:
                dll = m.group(1).lower()
                continue
            m = IMPORT_FN_RE.match(line)
            if m and dll:
                out.append((int(m.group(1), 16), dll, m.group(2)))
    return out


# --------------------------------------------------------------------------- #
# name stage
# --------------------------------------------------------------------------- #

def sanitize(s, maxlen=48):
    """Turn an arbitrary string into a plausible C identifier fragment."""
    s = re.sub(r"[^0-9A-Za-z]+", "_", s).strip("_")
    s = re.sub(r"_+", "_", s)
    if not s:
        return ""
    if s[0].isdigit():
        s = "n_" + s
    return s[:maxlen].rstrip("_")


def load_subsystems(path):
    """addr(hex str) -> subsystem label."""
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    # structure seen: dict with 'assignment' (addr->modNNNN), 'components'
    # list of {id,label,size,...,members:[addr,...]}, 'counts'
    comp = data.get("communities") if isinstance(data, dict) else None
    if isinstance(comp, list):
        for c in comp:
            label = c.get("label", "unlabeled")
            for a in c.get("members", []):
                out[str(a).lower()] = label
    return out


def cmd_name(args):
    corpus = args.corpus
    scan_path = os.path.join(corpus, "_scan.tsv")
    if not os.path.exists(scan_path):
        sys.exit(f"missing {scan_path} — run the scan stage first")

    imports = load_import_names(args.imports)
    imp_by_addr = {f"{a:x}": (dll, api) for a, dll, api in imports}
    imp_names = {api for _, _, api in imports}

    subs = load_subsystems(args.subsystems)

    # in-degree from edges
    indeg = Counter()
    if args.edges and os.path.exists(args.edges):
        with open(args.edges, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split("\t")
                if len(parts) >= 2:
                    indeg[parts[1].strip().lower()] += 1

    # existing hand-verified names must not be clobbered
    existing = {}
    names_path = os.path.join(corpus, "_names.tsv")
    if os.path.exists(names_path):
        with open(names_path, "r", encoding="utf-8") as fh:
            next(fh, None)
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2 and p[1]:
                    existing[p[0].lower()] = p[1]

    names_out = []   # (entry, name, confidence, tier, evidence)
    problems_out = []  # (entry, subsystem, problem, signals)
    used = Counter()

    def unique_name(base):
        n = used[base]
        used[base] += 1
        return base if n == 0 else f"{base}_{n:04d}"

    n_scan = 0
    with open(scan_path, "r", encoding="utf-8") as fh:
        for line in fh:
            p = line.rstrip("\n").split("\t")
            if len(p) < 6:
                continue
            n_scan += 1
            entry = p[0].lower()
            size = int(p[1])
            apis = [a for a in p[2].split("|") if a]
            strings = [s for s in p[3].split("|") if s]
            n_callees = int(p[4])
            n_data = int(p[5])
            callees_s = p[6] if len(p) > 6 else ""
            sub = subs.get(entry, "unlabeled")
            deg = indeg.get(entry, 0)

            if entry in existing:
                continue  # hand-verified ledger wins

            name = None
            conf = None
            tier = None
            evidence = ""

            # Tier 2: exact single-callee thunk (tiny, no data refs)
            if (0 <= size <= args.thunk_max and n_callees == 1
                    and n_data == 0 and callees_s):
                tgt = callees_s.split("|")[0]
                if tgt == entry:
                    # recursive function, not a thunk — fall through
                    tgt = None
                if tgt is not None and tgt in imp_by_addr:
                    api = imp_by_addr[tgt][1]
                    name = unique_name(f"wraps__{sanitize(api)}")
                    conf, tier = "high", "T2-thunk-import"
                    evidence = f"tail-calls import {api}; size={size}"
                elif tgt is not None:
                    name = unique_name(f"thunk__{sub}__{tgt}")
                    conf, tier = "high", "T2-thunk"
                    evidence = f"single callee FUN_{tgt}; size={size}"

            # Tier 3: single import API caller -> wraps__<api>
            elif len(apis) == 1 and size >= 0:
                api = apis[0]
                name = unique_name(f"wraps__{sanitize(api)}")
                conf, tier = "medium", "T3-single-api"
                evidence = f"calls {api}; size={size}; deg_in={deg}"

            # Tier 4: string-anchored
            elif strings:
                best = max(strings, key=len)
                frag = sanitize(best)
                if frag:
                    name = unique_name(f"str__{sub}__{frag}")
                    conf, tier = "medium", "T4-string"
                    evidence = f"strings={len(strings)}; size={size}"

            # Tier 5: hubs
            elif deg >= args.hub_deg:
                name = unique_name(f"hub__{sub}__{entry}")
                conf, tier = "low", "T5-hub"
                evidence = f"deg_in={deg}"

            if name:
                names_out.append((entry, name, conf, tier, evidence))
            else:
                sig = []
                if apis:
                    sig.append(f"apis={len(apis)}")
                if strings:
                    sig.append(f"strings={len(strings)}")
                sig.append(f"size={size}")
                sig.append(f"deg_in={deg}")
                problems_out.append((entry, sub, "no-mechanical-name",
                                     ";".join(sig)))

    # import thunks: addresses with no .c file
    corpus_stems = set()
    with open(scan_path, "r", encoding="utf-8") as fh:
        for line in fh:
            corpus_stems.add(line.split("\t", 1)[0].lower())
    thunk_rows = []
    for addr, dll, api in imports:
        a = f"{addr:x}"
        if a in corpus_stems:
            continue  # has a decompilation; handled by other tiers
        thunk_rows.append((a, f"imp__{sanitize(dll[:-4])}__{sanitize(api)}",
                           dll, api))
    thunk_rows.sort()

    names_path = os.path.join(corpus, "_names_all.tsv")
    with open(names_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tconfidence\ttier\tevidence\n")
        for row in sorted(names_out):
            fh.write("\t".join(row) + "\n")

    prob_path = os.path.join(args.problems_out or
                             os.path.join(corpus, "_naming_problems.tsv"), )
    with open(prob_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tsubsystem\tproblem\tsignals\n")
        for row in sorted(problems_out):
            fh.write("\t".join(row) + "\n")

    thunk_path = os.path.join(corpus, "_import_thunks.tsv")
    with open(thunk_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tdll\tapi\n")
        for row in thunk_rows:
            fh.write("\t".join(row) + "\n")

    print(f"scanned {n_scan} functions", flush=True)
    print(f"named {len(names_out)} -> {names_path}", flush=True)
    print(f"problems {len(problems_out)} -> {prob_path}", flush=True)
    print(f"import thunks {len(thunk_rows)} -> {thunk_path}", flush=True)
    tier_c = Counter(r[3] for r in names_out)
    for t, n in tier_c.most_common():
        print(f"  {t}: {n}", flush=True)


# --------------------------------------------------------------------------- #
# signatures stage — structural clustering by identical call-pattern
# --------------------------------------------------------------------------- #

def cmd_signatures(args):
    import hashlib
    corpus = args.corpus
    scan_path = os.path.join(corpus, "_scan.tsv")
    if not os.path.exists(scan_path):
        sys.exit(f"missing {scan_path} — run the scan stage first")

    subs = load_subsystems(args.subsystems)
    existing = set()
    for np in ("_names.tsv", "_names_all.tsv"):
        pth = os.path.join(corpus, np)
        if os.path.exists(pth):
            with open(pth, "r", encoding="utf-8") as fh:
                next(fh, None)
                for line in fh:
                    p = line.split("\t")
                    if len(p) >= 2 and p[1]:
                        existing.add(p[0].lower())

    # key -> list of entries
    groups = defaultdict(list)
    n_scanned = 0
    with open(scan_path, "r", encoding="utf-8") as fh:
        for line in fh:
            p = line.rstrip("\n").split("\t")
            if len(p) < 8:
                continue
            n_scanned += 1
            entry = p[0].lower()
            if entry in existing:
                continue
            apis = [a for a in p[2].split("|") if a]
            sig = p[7]
            dat_sig = p[8] if len(p) > 8 else ""
            n_callees = int(p[4])
            if len(apis) >= 2:
                key = ("api", tuple(sorted(apis)))
            elif sig and n_callees >= 2:
                key = ("callees", sig)
            elif dat_sig:
                key = ("data", dat_sig)
            else:
                continue
            groups[key].append(entry)

    out_rows = []
    grp_idx = Counter()
    for key, members in groups.items():
        if len(members) < args.min_group:
            continue
        kind = key[0]
        payload = key[1]
        if kind == "api":
            frag = "+".join(sanitize(a) for a in payload[:4])
        else:
            frag = hashlib.sha1(payload.encode()).hexdigest()[:10]
        if kind == "data":
            frag = "dat" + frag
        sub = subs.get(members[0], "unlabeled")
        base = f"grp__{sub}__{frag}"
        gid = grp_idx[base]
        grp_idx[base] += 1
        base = base if gid == 0 else f"{base}b{gid}"
        for i, m in enumerate(sorted(members)):
            out_rows.append((m, f"{base}__{i:04d}", "low", "T6-signature",
                             f"{kind}-group size={len(members)}"))

    sig_path = os.path.join(corpus, "_names_signature.tsv")
    with open(sig_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tconfidence\ttier\tevidence\n")
        for row in sorted(out_rows):
            fh.write("\t".join(row) + "\n")

    n_groups = sum(1 for v in groups.values() if len(v) >= args.min_group)
    print(f"scanned {n_scanned}; signature groups (>={args.min_group}): "
          f"{n_groups}; functions named: {len(out_rows)} -> {sig_path}",
          flush=True)


# --------------------------------------------------------------------------- #
# families stage — data-reference clustering: propagate family names
# --------------------------------------------------------------------------- #

_NUM_SUFFIX = re.compile(r"[_]{1,2}\d{1,4}$")


def _default_family_labels():
    """Path to the curated family-label file (docs/decompilation/naming/
    family-labels.tsv), resolved relative to this script's repo root.
    Returns None if not found."""
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(here)
    p = os.path.join(repo, "docs", "decompilation", "naming", "family-labels.tsv")
    return p if os.path.exists(p) else None


def _load_family_labels(path):
    """signature (comma-joined sorted data refs, no 0x) -> label."""
    labels = {}
    if not path or not os.path.exists(path):
        return labels
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and p[0] and p[1]:
                labels[p[0].strip().lower()] = p[1].strip()
    return labels


def cmd_families(args):
    """Group unnamed functions by their exact data-ref signature and name them
    after the family their already-named cluster-members belong to.

    Generated code families (see docs/decompilation/naming/
    generated-families-finding.md) emit identical bodies once per module; each
    member calls a *different* module-local helper (so callee-signature grouping
    fails) but references the *same* set of data globals. This stage recovers
    them: for every data-ref-signature cluster of size >= --min-size, unnamed
    members are named `<family_base>__NNNN`, where family_base is the dominant
    name of the cluster's named members, or a `dref__<global>__fam` placeholder
    when the cluster has none.

    A curated label in docs/decompilation/naming/family-labels.tsv (keyed by
    the exact comma-joined data-ref signature) overrides both the dominant name
    and the placeholder, so hand-verified semantic family names win.
    """
    corpus = args.corpus
    data_path = os.path.join(corpus, "_data.tsv")
    if not os.path.exists(data_path):
        sys.exit(f"missing {data_path}")

    # existing names must not be clobbered
    named = set()
    name_base = {}  # entry -> base name (suffix stripped)
    for np in ("_names.tsv", "_names_all.tsv"):
        pth = os.path.join(corpus, np)
        if not os.path.exists(pth):
            continue
        with open(pth, "r", encoding="utf-8") as fh:
            next(fh, None)
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2 and p[1]:
                    e = p[0].lower()
                    named.add(e)
                    name_base[e] = _NUM_SUFFIX.sub("", p[1])

    # function -> sorted data-ref signature
    func_refs = defaultdict(set)
    with open(data_path, "r", encoding="utf-8") as fh:
        for line in fh:
            p = line.rstrip("\n").split("\t")
            if len(p) == 2:
                func_refs[p[0].lower()].add(p[1].lower())

    sig_funcs = defaultdict(list)
    for func, refs in func_refs.items():
        if func in named:
            continue
        sig_funcs[tuple(sorted(refs))].append(func)

    fam_labels = _load_family_labels(getattr(args, "family_labels", None)
                                     or _default_family_labels())

    out_rows = []
    base_used = Counter()
    n_clusters = 0
    n_named_by = 0
    n_curated = 0
    for sig, members in sig_funcs.items():
        # Curated (hand-verified) labels apply at ANY cluster size; the
        # min-size threshold only gates automatic placeholder naming.
        curated_pre = fam_labels.get(",".join(sig))
        if len(members) < args.min_size and not curated_pre:
            continue
        n_clusters += 1
        members_sorted = sorted(members)
        # dominant base name among named members of this cluster
        base_counts = Counter()
        for m in members:
            if m in named:
                base_counts[name_base[m]] += 1
        curated = fam_labels.get(",".join(sig))
        if curated:
            base = curated
            n_curated += 1
        elif base_counts:
            base = base_counts.most_common(1)[0][0]
        else:
            base = f"dref__{sig[0]}__fam"
        b = base_used[base]
        base_used[base] += 1
        base = base if b == 0 else f"{base}b{b}"
        for i, m in enumerate(members_sorted):
            out_rows.append((m, f"{base}__{i:04d}", "low", "T7-family",
                             f"data-ref cluster size={len(members)}"))
            n_named_by += 1

    fam_path = os.path.join(corpus, "_names_family.tsv")
    with open(fam_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tconfidence\ttier\tevidence\n")
        for row in sorted(out_rows):
            fh.write("\t".join(row) + "\n")

    print(f"data-ref clusters (>={args.min_size}): {n_clusters} "
          f"({n_curated} curated); functions named: {n_named_by} -> {fam_path}",
          flush=True)


# --------------------------------------------------------------------------- #
# consolidate stage — merge all name sources into one authoritative view
# --------------------------------------------------------------------------- #

def _default_hand_ledger():
    """Path to the hand-curated ledger export (docs/decompilation/named-symbols.tsv),
    resolved relative to this script's repo root. Returns None if not found."""
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(here)
    p = os.path.join(repo, "docs", "decompilation", "named-symbols.tsv")
    return p if os.path.exists(p) else None


def cmd_consolidate(args):
    corpus = args.corpus
    # precedence: hand ledger > pipeline tiers > signature clusters
    sources = [("_names.tsv", "ledger"),
               ("_names_all.tsv", "pipeline"),
               ("_names_family.tsv", "family"),
               ("_names_signature.tsv", "signature")]
    best = {}  # entry -> (name, confidence, tier, evidence, src)
    rank = {"hand_ledger": -1, "ledger": 0, "pipeline": 1, "family": 2, "signature": 3}

    # The hand-curated ledger (docs/decompilation/named-symbols.tsv) is the
    # single source of truth and must always win over pipeline-generated names.
    # Without this, hand-verified names (e.g. spinlock_enter_reentrant) are
    # silently masked by pipeline placeholder names (hub_007) in the output.
    hand_ledger = getattr(args, "ledger", None) or _default_hand_ledger()
    n_hand = 0
    if hand_ledger and os.path.exists(hand_ledger):
        with open(hand_ledger, "r", encoding="utf-8") as fh:
            next(fh, None)  # header
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) < 2 or not p[1]:
                    continue
                e = p[0].lower()
                if e.startswith("0x"):
                    e = e[2:]
                best[e] = (p[1], p[5] if len(p) > 5 else "high", "hand",
                           p[4] if len(p) > 4 else "", "hand_ledger")
                n_hand += 1
    for fn, src in sources:
        pth = os.path.join(corpus, fn)
        if not os.path.exists(pth):
            continue
        with open(pth, "r", encoding="utf-8") as fh:
            next(fh, None)
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) < 2 or not p[1]:
                    continue
                e = p[0].lower()
                conf = p[2] if len(p) > 2 else ""
                tier = p[3] if len(p) > 3 else ""
                ev = p[4] if len(p) > 4 else ""
                if e not in best or rank[src] < rank[best[e][4]]:
                    best[e] = (p[1], conf, tier, ev, src)

    # every function in the corpus
    all_entries = set()
    scan_path = os.path.join(corpus, "_scan.tsv")
    if os.path.exists(scan_path):
        with open(scan_path, "r", encoding="utf-8") as fh:
            for line in fh:
                all_entries.add(line.split("\t", 1)[0].lower())
    # also include ledger-only entries not in scan
    all_entries |= set(best.keys())

    cons_path = os.path.join(corpus, "names_consolidated.tsv")
    with open(cons_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tconfidence\ttier\tevidence\tsource\n")
        for e in sorted(best):
            name, conf, tier, ev, src = best[e]
            fh.write(f"{e}\t{name}\t{conf}\t{tier}\t{ev}\t{src}\n")

    unnamed = all_entries - set(best.keys())
    prob_path = os.path.join(corpus, "naming_problems.tsv")
    subs = load_subsystems(args.subsystems)
    with open(prob_path, "w", encoding="utf-8") as fh:
        fh.write("entry\tsubsystem\tproblem\tsignals\n")
        for e in sorted(unnamed):
            fh.write(f"{e}\t{subs.get(e, 'unlabeled')}\tunnamed\t\n")

    print(f"consolidated named: {len(best)} -> {cons_path}", flush=True)
    print(f"unnamed (problem log): {len(unnamed)} -> {prob_path}", flush=True)
    by_src = Counter(v[4] for v in best.values())
    for s, n in by_src.most_common():
        print(f"  source {s}: {n}", flush=True)


# --------------------------------------------------------------------------- #
# report stage
# --------------------------------------------------------------------------- #

def cmd_report(args):
    corpus = args.corpus
    names_path = os.path.join(corpus, "_names_all.tsv")
    prob_path = os.path.join(corpus, "_naming_problems.tsv")
    tier_c = Counter()
    sub_c = Counter()
    total = 0
    with open(names_path, "r", encoding="utf-8") as fh:
        next(fh, None)
        for line in fh:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4:
                total += 1
                tier_c[p[3]] += 1
    n_prob = 0
    if os.path.exists(prob_path):
        with open(prob_path, "r", encoding="utf-8") as fh:
            next(fh, None)
            for line in fh:
                n_prob += 1
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2:
                    sub_c[p[1]] += 1
    print(f"named: {total}  problems: {n_prob}")
    for t, n in tier_c.most_common():
        print(f"  {t}: {n}")
    print("problems by subsystem:")
    for s, n in sub_c.most_common(12):
        print(f"  {s}: {n}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan")
    p.add_argument("--corpus", required=True)
    p.add_argument("--imports", default=None)
    p.add_argument("--jobs", type=int, default=14)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("name")
    p.add_argument("--corpus", required=True)
    p.add_argument("--imports", required=True)
    p.add_argument("--edges", default=None)
    p.add_argument("--subsystems", default=None)
    p.add_argument("--hub-deg", type=int, default=200)
    p.add_argument("--thunk-max", type=int, default=96)
    p.add_argument("--problems-out", default=None)
    p.set_defaults(func=cmd_name)

    p = sub.add_parser("signatures")
    p.add_argument("--corpus", required=True)
    p.add_argument("--subsystems", default=None)
    p.add_argument("--min-group", type=int, default=3)
    p.set_defaults(func=cmd_signatures)

    p = sub.add_parser("families")
    p.add_argument("--corpus", required=True)
    p.add_argument("--min-size", type=int, default=50)
    p.add_argument("--family-labels", default=None,
                   help="curated family-label TSV (default: docs/decompilation/naming/family-labels.tsv)")
    p.set_defaults(func=cmd_families)

    p = sub.add_parser("consolidate")
    p.add_argument("--corpus", required=True)
    p.add_argument("--subsystems", default=None)
    p.add_argument("--ledger", default=None,
                   help="hand-curated ledger TSV (default: docs/decompilation/named-symbols.tsv)")
    p.set_defaults(func=cmd_consolidate)

    p = sub.add_parser("report")
    p.add_argument("--corpus", required=True)
    p.set_defaults(func=cmd_report)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()