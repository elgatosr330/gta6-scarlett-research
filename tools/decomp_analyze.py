#!/usr/bin/env python3
"""
decomp_analyze.py — index, cluster, auto-name and document a Ghidra decompiled-C corpus.

DMCA-safe by design: it only ever emits addresses, sizes, degrees, inferred names and
short string *keywords* (never full source). Point it at a corpus dir of `<name>.c`
files produced by the DecompileAllFunctions / DecompileQueueBatch Ghidra scripts.

Subcommands:
  index   Parse every .c file -> <corpus>/_index.tsv (+ _index.json)
  cluster Assign each function to a subsystem -> <corpus>/_subsystems.json
  name    Suggest names (thunks/import-wrappers/string-anchored/hubs) -> <corpus>/_names.tsv
  docs    Render DMCA-safe per-subsystem markdown into an output dir

Usage:
  python3 decomp_analyze.py index   --corpus work/decomp_all [--call-graph call_graph.pkl]
  python3 decomp_analyze.py cluster --corpus work/decomp_all
  python3 decomp_analyze.py name    --corpus work/decomp_all
  python3 decomp_analyze.py docs    --corpus work/decomp_all --out ../gta6-scarlett-research/docs/decompilation/subsystems
"""

import argparse
import json
import math
import os
import pickle
import re
import sys
from collections import Counter, defaultdict

# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #

HEADER_RE = re.compile(r"//\s*function:\s*(FUN_[0-9a-fA-F]+)\s*@?\s*([0-9a-fA-F]*)")
SIZE_RE = re.compile(r"expected size\s+(\d+)")
CALLERS_RE = re.compile(r"callers\s+(\d+)")
# See name_all.py: a leading \b never fires inside `thunk_FUN_xxx` (the `_`
# before FUN_ is a word char), so every thunk call site was dropped from the
# callee sets / edge list. `PTR_FUN_xxx` is an address-of (data), excluded.
FUN_REF_RE = re.compile(r"(?<!PTR_)(?:thunk_)?FUN_([0-9a-fA-F]{6,})\b")
DAT_REF_RE = re.compile(r"\bDAT_([0-9a-fA-F]{6,})\b")
STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')

# API / import identifiers that Ghidra surfaces by name in decompiled C.
API_PATTERNS = {
    "xmem": re.compile(r"\bXMem[A-Za-z0-9_]+\b"),
    "d3d12": re.compile(r"\b(D3D12|DXGI)[A-Za-z0-9_]+\b"),
    "win32": re.compile(
        r"\b(VirtualAlloc|VirtualFree|VirtualProtect|CreateFile[A-Z]*|ReadFile|WriteFile|"
        r"CreateThread|Sleep|GetTickCount|OutputDebugString|LoadLibrary[A-Za-z]*|"
        r"GetProcAddress|Interlocked[A-Za-z]+)\b"
    ),
}


def parse_one(path):
    """Parse a single decompiled .c file into a record dict."""
    name = os.path.basename(path)
    rec = {
        "file": name,
        "entry": None,
        "size": 0,
        "callers_hdr": 0,
        "calls_to": set(),
        "data_refs": set(),
        "strings": [],
        "apis": {},
    }
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return rec

    m = HEADER_RE.search(text)
    if m:
        rec["entry"] = int(m.group(1).replace("FUN_", ""), 16)
    else:
        # fall back to the hex in the filename (qNNNNN_<HEX>.c)
        base = os.path.splitext(name)[0]
        tail = base.split("_")[-1]
        if re.fullmatch(r"[0-9a-fA-F]+", tail):
            rec["entry"] = int(tail, 16)

    sm = SIZE_RE.search(text)
    if sm:
        rec["size"] = int(sm.group(1))
    cm = CALLERS_RE.search(text)
    if cm:
        rec["callers_hdr"] = int(cm.group(1))

    for fm in FUN_REF_RE.finditer(text):
        a = int(fm.group(1), 16)
        if a != rec["entry"]:
            rec["calls_to"].add(a)
    for dm in DAT_REF_RE.finditer(text):
        rec["data_refs"].add(int(dm.group(1), 16))
    for stm in STR_RE.finditer(text):
        s = stm.group(1)
        if len(s) >= 3:
            rec["strings"].append(s)

    for key, rx in API_PATTERNS.items():
        hits = set(rx.findall(text))
        if hits:
            rec["apis"][key] = sorted(hits)
    return rec


def build_index(corpus, call_graph_path=None):
    files = sorted(f for f in os.listdir(corpus) if f.endswith(".c"))
    print(f"[index] {len(files)} .c files in {corpus}")
    records = {}
    for i, fn in enumerate(files, 1):
        rec = parse_one(os.path.join(corpus, fn))
        if rec["entry"] is not None:
            records[rec["entry"]] = rec
        if i % 2000 == 0:
            print(f"[index]   {i}/{len(files)}")

    # Build the call graph FROM THE CORPUS (Ghidra's current view): each file's
    # FUN_* refs are its callees. Restrict edges to functions present in this corpus.
    deg_in, deg_out = {}, {}
    edge_lines = []
    for a, r in records.items():
        ha = format(a, 'x')
        for b in r["calls_to"]:
            if b in records and b != a:
                hb = format(b, 'x')
                edge_lines.append(f"{ha}\t{hb}")
                deg_out[a] = deg_out.get(a, 0) + 1
                deg_in[b] = deg_in.get(b, 0) + 1
    epath = os.path.join(corpus, "_edges.tsv")
    with open(epath, "w", encoding="utf-8") as out:
        out.write("\n".join(edge_lines) + ("\n" if edge_lines else ""))
    print(f"[index] corpus call graph: {len(records)} fns, {len(edge_lines)} edges -> {epath}")

    # per-function data refs (for rare-global co-reference clustering)
    dpath = os.path.join(corpus, "_data.tsv")
    with open(dpath, "w", encoding="utf-8") as out:
        for a in sorted(records):
            r = records[a]
            if r["data_refs"]:
                out.write(format(a, 'x') + "\t" + ",".join(format(b, 'x') for b in sorted(r["data_refs"])) + "\n")

    tsv = os.path.join(corpus, "_index.tsv")
    with open(tsv, "w", encoding="utf-8") as out:
        out.write("entry\tsize\tcallers\tdesc\tcalls_to\tdata_refs\tapis\tstrings\n")
        for a in sorted(records):
            r = records[a]
            apis = ";".join(f"{k}:{','.join(v)}" for k, v in sorted(r["apis"].items()))
            strs = "|".join(s.replace("\t", " ")[:80] for s in r["strings"][:12])
            out.write(
                f"{a:x}\t{r['size']}\t{r['callers_hdr']}\t{deg_in.get(a, 0)}\t"
                f"{len(r['calls_to'])}\t{len(r['data_refs'])}\t{apis}\t{strs}\n"
            )

    # compact json for the later phases (drop per-file sets to keep it lean)
    jpath = os.path.join(corpus, "_index.json")
    with open(jpath, "w", encoding="utf-8") as out:
        json.dump(
            {
                format(a, 'x'): {
                    "size": r["size"],
                    "callers": r["callers_hdr"],
                    "deg_in": deg_in.get(a, 0),
                    "n_calls": len(r["calls_to"]),
                    "n_data": len(r["data_refs"]),
                    "apis": r["apis"],
                    "strings": r["strings"][:16],
                }
                for a, r in records.items()
            },
            out,
        )
    print(f"[index] wrote {tsv} and {jpath} ({len(records)} functions)")
    return tsv


# --------------------------------------------------------------------------- #
# Clustering into subsystems
# --------------------------------------------------------------------------- #

# keyword -> subsystem. Matched case-insensitively against strings + api names.
SUBSYSTEM_KEYWORDS = {
    "rendering": [
        "draw", "render", "pso", "shader", "texture", "mesh", "material", "alphaprepass",
        "cull", "depth", "light", "shadow", "wet", "dust", "skin", "decal", "underwater",
        "geometry", "vertex", "pixel", "blend", "scissor", "viewport", "framebuffer",
        "prez", "occlusion", "reflection", "refraction", "normalmap", "specular",
    ],
    "audio": [
        "audio", "sound", "music", "voice", "wave", "sample", "speaker", "mixer",
        "xaudio", "reverb", "channel",
    ],
    "ui_scripting": [
        "adobe", "as3", "actionscript", "eventphase", "bubbles", "cancelable", "shiftkey",
        "keydown", "keyup", "mouseover", "json", "tostring", "valueof", "pso.meta",
        "label", "panel", "button", "font", "glyph",
    ],
    "input_events": [
        "event", "phase", "bubble", "cancel", "key", "mouse", "touch", "controller",
        "gamepad", "pad", "axis", "trigger",
    ],
    "memory_xmem": [
        "xmem", "virtualalloc", "physicalpages", "heap", "alloc", "free", "pool", "arena",
        "commit", "reserve",
    ],
    "networking": [
        "http", "url", "socket", "network", "auth", "authentication", "packet", "server",
        "client", "connect", "request", "response",
    ],
    "physics": [
        "physics", "collision", "rigid", "joint", "raycast", "gravity", "velocity",
        "momentum",
    ],
    "animation": [
        "anim", "skeleton", "bone", "pose", "keyframe", "morph", "blendshape",
    ],
}

# strings too generic to be a signal on their own
GENERIC_STRINGS = {
    "type", "value", "length", "meta", "text", "fixed", "default", "json", "null",
    "true", "false", "%s %s", "%s.%s", "toString", "valueOf", "slice", "toLocaleString",
}


def score_subsystems(rec):
    """Return {subsystem: score} for a record based on strings + api names."""
    blob_parts = [s.lower() for s in rec["strings"]]
    for k, v in rec["apis"].items():
        blob_parts.extend(x.lower() for x in v)
    blob = " ".join(blob_parts)
    scores = {}
    for sub, kws in SUBSYSTEM_KEYWORDS.items():
        sc = 0
        for kw in kws:
            if kw in blob:
                # longer / more specific keywords weigh more
                sc += len(kw)
        if sc > 0:
            scores[sub] = sc
    return scores


# Minimum support for community labeling: a keyword only counts toward a
# subsystem's score if it appears in at least this many DISTINCT functions of
# the community. Without this floor a single generic substring ("response" in 2
# of 54,506 functions) labels the whole community — observed in the wild: both
# giant Louvain communities were labeled "networking" on exactly that basis.
MIN_SUPPORT_ABS = 3
MIN_SUPPORT_FRAC = 0.01


def _label_community(idx, members):
    """Label a community via per-function document frequency + min support.

    Returns (label, score). A subsystem wins only if its keyword signal appears
    in >= max(MIN_SUPPORT_ABS, ceil(MIN_SUPPORT_FRAC * len(members))) distinct
    functions. Communities where no subsystem reaches support become "unlabeled"
    — the honest result for the address-spanning mixed communities Louvain
    produces on this small-world call graph (infrastructure hubs — TLS getters,
    allocator wrappers, no-op stubs, spinlocks — bridge every subsystem).
    """
    S = len(members)
    min_support = max(MIN_SUPPORT_ABS, math.ceil(MIN_SUPPORT_FRAC * S))
    df = Counter()
    for h in members:
        r = idx.get(h, {})
        blob = " ".join(s.lower() for s in r.get("strings", []))
        for v in r.get("apis", {}).values():
            blob += " " + " ".join(x.lower() for x in v)
        for sub, kws in SUBSYSTEM_KEYWORDS.items():
            if any(kw in blob for kw in kws):
                df[sub] += 1
    scores = {sub: n for sub, n in df.items() if n >= min_support}
    if not scores:
        return "unlabeled", 0
    best = max(scores, key=scores.get)
    return best, scores[best]


def cluster(corpus, call_graph_path=None):
    import networkx as nx

    jpath = os.path.join(corpus, "_index.json")
    with open(jpath, "r", encoding="utf-8") as fh:
        idx = json.load(fh)
    active = set(idx.keys())  # hex strings of the live (decompiled) functions

    # Build an undirected call graph from the corpus-derived edge list (aligned
    # with Ghidra's current function boundaries).
    G = nx.Graph()
    epath = os.path.join(corpus, "_edges.tsv")
    if os.path.exists(epath):
        for ha in active:
            G.add_node(ha)
        n_edges = 0
        with open(epath, "r", encoding="utf-8") as fh:
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) == 2 and p[0] in active and p[1] in active:
                    G.add_edge(p[0], p[1])
                    n_edges += 1
        # rare-global co-reference: functions sharing an uncommon DAT_* are coupled.
        dpath = os.path.join(corpus, "_data.tsv")
        if os.path.exists(dpath):
            from collections import defaultdict as _dd
            dat_to_fns = _dd(list)
            with open(dpath, "r", encoding="utf-8") as fh:
                for line in fh:
                    p = line.rstrip("\n").split("\t")
                    if len(p) != 2:
                        continue
                    fn = p[0]
                    if fn not in active:
                        continue
                    for d in p[1].split(","):
                        dat_to_fns[d].append(fn)
            n_data_edges = 0
            for d, fns in dat_to_fns.items():
                uniq = list(dict.fromkeys(fns))
                if 2 <= len(uniq) <= 6:  # rare global -> small clique is safe
                    for i in range(len(uniq)):
                        for j in range(i + 1, len(uniq)):
                            if not G.has_edge(uniq[i], uniq[j]):
                                G.add_edge(uniq[i], uniq[j])
                                n_data_edges += 1
            print(f"[cluster] + {n_data_edges} rare-global co-reference edges")
        print(f"[cluster] graph over active set: {G.number_of_nodes()} nodes, "
              f"{G.number_of_edges()} edges (from _edges.tsv)")
    else:
        for ha in active:
            G.add_node(ha)

    # Louvain community detection (deterministic seed).
    comms = nx.community.louvain_communities(G, resolution=1.0, seed=42)
    comms = sorted(comms, key=len, reverse=True)

    assignment = {}
    communities = []
    label_counts = Counter()
    for cid, members in enumerate(comms):
        mset = set(members)
        total_bytes = 0
        for h in mset:
            total_bytes += idx.get(h, {}).get("size", 0)
        label, sc = _label_community(idx, mset)
        # top hubs by degree within the community
        deg = {h: G.degree(h) for h in mset}
        top_hubs = sorted(mset, key=lambda h: (deg[h], int(h, 16)), reverse=True)[:25]
        communities.append({
            "id": cid,
            "label": label,
            "size": len(mset),
            "total_bytes": total_bytes,
            "top_hubs": top_hubs,
            "members": sorted(mset, key=lambda h: int(h, 16)),
        })
        for h in mset:
            assignment[h] = f"mod{cid:04d}"
        label_counts[label] += len(mset)

    out = os.path.join(corpus, "_subsystems.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"assignment": assignment,
                   "communities": communities,
                   "counts": dict(label_counts)}, fh)
    print(f"[cluster] wrote {out} ({len(communities)} communities)")
    for lab, n in label_counts.most_common():
        print(f"          {lab:<16} {n}")
    return out


# --------------------------------------------------------------------------- #
# Auto-naming
# --------------------------------------------------------------------------- #

def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s[:32] or "x"


def name(corpus, top_hubs=40):
    jpath = os.path.join(corpus, "_index.json")
    with open(jpath, "r", encoding="utf-8") as fh:
        idx = json.load(fh)

    # hex -> module label (so string-anchored names carry their subsystem prefix)
    labels = {}
    spath = os.path.join(corpus, "_subsystems.json")
    if os.path.exists(spath):
        with open(spath, "r", encoding="utf-8") as fh:
            subsys = json.load(fh)
        for c in subsys.get("communities", []):
            lab = slugify(c["label"]).replace("-", "_") or "mod"
            for h in c["members"]:
                labels[h] = lab

    # hubs by in-degree
    hubs = sorted(idx.items(), key=lambda kv: kv[1].get("deg_in", 0), reverse=True)[:top_hubs]
    hub_rank = {hexa: i + 1 for i, (hexa, _) in enumerate(hubs)}

    names = {}
    conf = Counter()
    for hexa, r in idx.items():
        size = r["size"]
        n_calls = r["n_calls"]
        apis = r["apis"]
        strings = [s for s in r["strings"] if s.lower() not in GENERIC_STRINGS]

        nm, c = None, 0
        # 1) import wrapper: small + references a named API
        api_names = [x for v in apis.values() for x in v]
        if size and size <= 256 and len(api_names) == 1 and n_calls <= 2:
            nm, c = f"wrap_{slugify(api_names[0])}", "high"
        # 2) thunk: tiny + exactly one call target, no strings
        elif size and size <= 96 and n_calls == 1 and not strings:
            nm, c = f"thunk_to_{hexa}_t", "high"  # target resolved below if present
        # 3) string-anchored (prefixed with the module label when known)
        elif strings:
            anchor = max(strings, key=len)
            sub = labels.get(hexa, "misc")
            nm, c = f"{sub}_{slugify(anchor)}", "medium"
        # 4) hub marker
        if hexa in hub_rank and nm is None:
            nm, c = f"hub_{hub_rank[hexa]:03d}", "low"

        if nm:
            names[hexa] = {"name": nm, "confidence": c}
            conf[c] += 1

    out = os.path.join(corpus, "_names.tsv")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("entry\tname\tconfidence\n")
        for hexa in sorted(names):
            fh.write(f"{hexa}\t{names[hexa]['name']}\t{names[hexa]['confidence']}\n")
    print(f"[name] wrote {out} ({len(names)} named)")
    for c, n in conf.most_common():
        print(f"          {c:<8} {n}")
    return out


# --------------------------------------------------------------------------- #
# DMCA-safe docs
# --------------------------------------------------------------------------- #

def docs(corpus, outdir, max_docs=60):
    jpath = os.path.join(corpus, "_index.json")
    with open(jpath, "r", encoding="utf-8") as fh:
        idx = json.load(fh)
    spath = os.path.join(corpus, "_subsystems.json")
    with open(spath, "r", encoding="utf-8") as fh:
        subsys = json.load(fh)
    communities = subsys.get("communities", [])
    npath = os.path.join(corpus, "_names.tsv")
    names = {}
    if os.path.exists(npath):
        with open(npath, "r", encoding="utf-8") as fh:
            next(fh)
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) == 3:
                    names[p[0]] = (p[1], p[2])

    os.makedirs(outdir, exist_ok=True)
    index_lines = ["# Decompiled Subsystem Map", "",
                   "DMCA-safe: addresses, sizes and inferred roles only. No source.", "",
                   f"Modules found by call-graph community detection over the live function set; "
                   f"each module is labeled from its aggregate string/API signal.", ""]

    written = 0
    for c in communities:
        if written >= max_docs:
            break
        cid, label = c["id"], c["label"]
        members = c["members"]
        fname = f"mod{cid:04d}_{slugify(label).replace('-', '_')}.md"
        with open(os.path.join(outdir, fname), "w", encoding="utf-8") as fh:
            fh.write(f"# Module mod{cid:04d} — {label}\n\n")
            fh.write(f"- functions: **{c['size']}**\n")
            fh.write(f"- total bytes (decompiled size): **{c['total_bytes']:,}**\n\n")
            fh.write("## Top hubs (by call-graph degree)\n\n")
            fh.write("| entry | size | deg_in | inferred name |\n|---|---|---|---|\n")
            for h in c["top_hubs"]:
                r = idx.get(h, {})
                nm = names.get(h, ("", ""))[0]
                fh.write(f"| 0x{h} | {r.get('size', 0)} | {r.get('deg_in', 0)} | {nm or '—'} |\n")
            anchored = [h for h in members
                        if names.get(h, ("", ""))[0]
                        and not names[h][0].startswith(("hub_", "thunk_"))][:40]
            if anchored:
                fh.write("\n## Notable string-anchored functions\n\n")
                fh.write("| entry | inferred name | size |\n|---|---|---|\n")
                for h in anchored:
                    r = idx.get(h, {})
                    fh.write(f"| 0x{h} | {names[h][0]} | {r.get('size', 0)} |\n")
            fh.write("\n> Inferred from call-graph community + string literals. Confidence varies; "
                     "verify against disassembly before relying on a name.\n")
        index_lines.append(f"- [mod{cid:04d} {label}]({fname}) — {c['size']} fns, {c['total_bytes']:,} B")
        written += 1

    with open(os.path.join(outdir, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(index_lines) + "\n")
    print(f"[docs] wrote {written} module docs + README into {outdir}")


# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["index", "cluster", "name", "docs"])
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--call-graph", default=None)
    ap.add_argument("--out", default=None, help="output dir for 'docs'")
    args = ap.parse_args()

    if args.cmd == "index":
        build_index(args.corpus, args.call_graph)
    elif args.cmd == "cluster":
        cluster(args.corpus, args.call_graph)
    elif args.cmd == "name":
        name(args.corpus)
    elif args.cmd == "docs":
        if not args.out:
            sys.exit("docs requires --out")
        docs(args.corpus, args.out)


if __name__ == "__main__":
    main()
