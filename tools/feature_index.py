#!/usr/bin/env python3
"""Build the renderer feature index: "where is feature Y" for the title binary.

The decompile is symbol-free (it answers "what does address X do"), so the
index into the renderer comes from two greppable sides, joined by name:

  LARP side   ~/tools/CNF-larp/shaders/replace/<hash>.<stage>.hlsl
              Each header names the console program and describes what it
              reads/writes (table offsets). Public larp tree.

  TITLE side  work/decomp_full/*.c
              The renderer is a string-named feature registry: passes are
              looked up through FUN_141adcc20("<name>") (146 features) and
              draw passes through FUN_1415f2230("<name>"). Every literal hit
              names the function (file = address) that references it.

The join is token overlap between larp program names and title feature
strings — INFERRED, marked as such. The 16-hex console shader hashes do NOT
appear anywhere in the decompile (verified by full-corpus grep), so there is
no direct hash bridge; names are the only join.

Outputs (all DMCA-safe: larp's own program names + short title-side feature
identifiers + addresses; no decompiled source, no game content):
  docs/decompilation/feature-index-larp.tsv   one row per replacement shader
  docs/decompilation/feature-index-title.tsv  one row per title feature string
  docs/decompilation/feature-index.md         the human-readable index

Usage:
  python3 tools/feature_index.py [larp-checkout] [decomp-corpus-dir]
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_LARP = Path.home() / "tools" / "CNF-larp"
DEFAULT_CORPUS = (Path.home() / "Documents" / "Grand Theft Auto VI"
                  / "GTA 6 Decompilation" / "work" / "decomp_full")

LOOKUP_FUNCS = ("FUN_141adcc20", "FUN_1415f2230")


def parse_larp_shaders(larp: Path):
    """Yield (hash, stage, name, summary, offsets) per replacement .hlsl."""
    out = []
    for f in sorted((larp / "shaders" / "replace").glob("*.hlsl")):
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        file_stage = f.name.split(".")[1]  # <hash>.<stage>.hlsl
        hi = next((i for i, ln in enumerate(lines) if ln.strip()), None)
        hdr = lines[hi] if hi is not None else ""  # header may sit below a blank line
        m = re.match(r"^//[ \t]*([0-9a-f]{16}),[ \t]*([a-z]+):[ \t]*([A-Za-z0-9_]+)\.[ \t]*(.*)$", hdr)
        if m:  # "// <hash>, <stage>: <Name>. prose" (dot required, else "the ..." reads as a name)
            h, stage, name, first = m.groups()
        else:
            m = re.match(r"^//[ \t]*([0-9a-f]{16})\s*\(([A-Za-z0-9_]+)\):[ \t]*(.*)$", hdr)
            if m:  # "// <hash> (<Name>): prose"
                h, name, first = m.groups()
                stage = file_stage
            else:
                m = re.match(r"^//[ \t]*([0-9a-f]{16}),[ \t]*([a-z]+),[ \t]*(.*)$", hdr)
                if m:  # "// <hash>, <stage>, prose" (no program name)
                    h, stage, first = m.groups()
                    name = None
                else:
                    m = re.match(r"^//[ \t]*([0-9a-f]{16}),[ \t]*([a-z]+)\s*\([^)]*\)[.:]?[ \t]*(.*)$", hdr)
                    if m:  # "// <hash>, <stage> (thread group). prose" (no program name)
                        h, stage, first = m.groups()
                        name = None
                    else:
                        m = re.match(r"^//[ \t]*([0-9a-f]{16}),[ \t]*([a-z]+):[ \t]*(.*)$", hdr)
                        if not m:  # unparseable header
                            print(f"warn: unparseable header in {f.name}", file=sys.stderr)
                            continue
                        h, stage, first = m.groups()
                        name = None
        # prose paragraph: comment lines after the header until a blank comment or 'The code:'
        para = [first] if first.strip() else []
        for ln in (lines[hi + 1:] if hi is not None else []):
            s = ln[2:].strip() if ln.startswith("//") else None
            if s is None or s == "" or s.startswith("The code:"):
                break
            para.append(s)
        summary = " ".join(para)
        summary = re.sub(r"\s+", " ", summary).strip()[:400]
        header_block = "\n".join(lines[:60])  # prose only, before the disassembly
        offs = sorted(set(re.findall(r"table (\d) \+0x([0-9a-f]+)", header_block)))
        out.append((h, stage, name, summary, "; ".join(f"t{a}+0x{b}" for a, b in offs)))
    return out


def extract_title_features(corpus: Path):
    """One pass over the corpus -> {feature: {"lookup": [addrs], "pass": [addrs]}}."""
    feat = defaultdict(lambda: {"lookup": set(), "pass": set()})
    pat = re.compile(r"(FUN_141adcc20|FUN_1415f2230)\(\"([^\"]+)\"")
    n_files = 0
    for f in corpus.iterdir():
        if not f.name.endswith(".c"):
            continue
        n_files += 1
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in pat.finditer(text):
            func, name = m.group(1), m.group(2)
            feat[name]["lookup" if func == "FUN_141adcc20" else "pass"].add(f.stem)
    print(f"title side: {n_files} files scanned, {len(feat)} distinct feature strings")
    return feat


def tokens(name: str):
    """CamelCase/underscore tokens of a larp program name, minus stage/hash noise."""
    n = re.sub(r"^(CS|PS|VS|GS|HS|DS)_", "", name)
    n = re.sub(r"_Wrapped$", "", n)
    n = re.sub(r"_[0-9a-f]{6,}$", "", n)          # trailing hash suffix
    n = re.sub(r"[0-9]+", " ", n)
    parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+", n)
    return {p.lower() for p in parts if len(p) >= 4}


# common words that are too generic to carry a match on their own
STOP = {"temporal", "standard", "shared", "primary", "secondary", "general",
        "default", "wrapped", "scalarized", "combined", "reduced", "generate",
        "update", "render", "shadow", "tiled", "trace"}


def match_features(larp_name: str, feat):
    """Token-overlap join. Returns [(feature, score)] best-first; INFERRED."""
    toks = tokens(larp_name)
    scored = []
    for name in feat:
        low = name.lower()
        hits = sum(1 for t in toks if t in low and t not in STOP)
        # a single distinctive token (>=8 chars, not generic) also counts
        strong = any(len(t) >= 8 and t not in STOP and t in low for t in toks)
        if hits >= 2 or strong:
            scored.append((name, hits))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored[:5]


def main():
    larp = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LARP
    corpus = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_CORPUS
    shaders = parse_larp_shaders(larp)
    feat = extract_title_features(corpus)

    out_dir = REPO / "docs" / "decompilation"
    # ---- larp-side TSV
    rows = []
    for h, stage, name, summary, offs in shaders:
        matches = match_features(name, feat) if name else []
        mfeats = "; ".join(n for n, _ in matches)
        addrs = sorted({a for n, _ in matches for a in feat[n]["lookup"] | feat[n]["pass"]})
        rows.append([h, stage, name or "(unnamed)", summary, offs, mfeats, "; ".join(addrs)])
    (out_dir / "feature-index-larp.tsv").write_text(
        "\t".join(["hash", "stage", "larp_name", "summary", "table_offsets",
                   "matched_title_features(inferred)", "title_addrs"]) + "\n"
        + "".join("\t".join(c.replace("\t", " ") for c in r) + "\n" for r in rows),
        encoding="utf-8")

    # ---- title-side TSV
    trows = []
    for name in sorted(feat):
        d = feat[name]
        addrs = sorted(d["lookup"] | d["pass"])
        reg = "+".join(k for k in ("lookup", "pass") if d[k])
        trows.append([name, reg, str(len(addrs)), "; ".join(addrs)])
    (out_dir / "feature-index-title.tsv").write_text(
        "\t".join(["feature", "registry", "addr_count", "addrs"]) + "\n"
        + "".join("\t".join(r) + "\n" for r in trows),
        encoding="utf-8")

    # ---- markdown
    md = []
    md.append("# Renderer feature index — \"where is feature Y\" (2026-12-09)\n")
    md.append("The decompile is symbol-free: it answers *what does address X do*, not "
              "*where is feature Y*. This file closes that gap for the renderer by joining two "
              "greppable sides on **names**:\n\n"
              "- **Larp side** — `CNF-larp/shaders/replace/<hash>.<stage>.hlsl` headers name each "
              "console program and describe what it reads/writes (larp's public tree).\n"
              "- **Title side** — the renderer is a string-named feature registry: "
              "`FUN_141adcc20(\"<name>\")` (146 features) and `FUN_1415f2230(\"<name>\")` (draw passes). "
              "Every literal hit names the function — file name = address — that references it.\n\n"
              "**The join is token overlap between larp program names and title feature strings: "
              "`inferred`, not observed.** The 16-hex console shader hashes do NOT appear anywhere in "
              "the decompile (full-corpus grep, zero hits), so there is no direct hash bridge.\n\n"
              "Machine-readable: [`feature-index-larp.tsv`](feature-index-larp.tsv) and "
              "[`feature-index-title.tsv`](feature-index-title.tsv). Regenerate with "
              "`python3 tools/feature_index.py [larp-checkout] [decomp-corpus]`.\n")

    md.append("## Replacement shaders -> title features (the bridge)\n")
    md.append("| larp program | stage | matched title feature(s) `inferred` | title address(es) |\n|---|---|---|---|")
    for h, stage, name, summary, offs, mfeats, addrs in rows:
        mf = ", ".join(f"`{x}`" for x in mfeats.split("; ") if x) or "—"
        ad = ", ".join(f"`0x{x}`" for x in addrs.split("; ") if x) or "—"
        md.append(f"| `{name}` | {stage} | {mf} | {ad} |")

    md.append("\n## Title feature registry -> addresses (the lookup)\n")
    md.append("Every string-named render feature/draw-pass and the function(s) that reference it. "
              "`lookup` = `FUN_141adcc20`, `pass` = `FUN_1415f2230`. Addresses are file names in "
              "`work/decomp_full/` (image base `0x140000000`).\n")
    md.append("| feature | registry | #addrs | address(es) |\n|---|---|---:|---|")
    for name, reg, cnt, addrs in trows:
        ad = ", ".join(f"`0x{x}`" for x in addrs.split("; ")[:6])
        if len(addrs.split("; ")) > 6:
            ad += f", … (+{len(addrs.split('; ')) - 6})"
        md.append(f"| `{name}` | {reg} | {cnt} | {ad} |")

    md.append("\n## Caveats\n\n"
              "- Matches are `inferred` (token overlap); verify against the HLSL prose before patching.\n"
              "- A feature with zero addresses here is referenced only through pointer tables "
              "(no inline literal) — those need a data-section trace, not a string grep.\n"
              "- The 146/97 counts match [rendering.md](subsystems/focus-analysis/rendering.md); "
              "this file adds the *addresses* that doc only implied.\n")

    (out_dir / "feature-index.md").write_text("\n".join(md), encoding="utf-8")
    print(f"wrote feature-index.md + 2 TSVs: {len(shaders)} larp shaders, {len(feat)} title features")


if __name__ == "__main__":
    main()
