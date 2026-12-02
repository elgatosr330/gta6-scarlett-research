#!/usr/bin/env python3
"""Render Ghidra XMem call-site extraction into a markdown inventory.

Input : xmem_callsites.json (produced by the Ghidra postScript in
        ghidra_projects/scarlett/scripts/XMemCallSites.java)
Output: markdown document with per-import summaries and full call-site
        listings grouped by caller function, ready for human classification.

Usage: analyze_callsites.py xmem_callsites.json -o docs/research/xmem-call-sites.md
"""
import argparse
import json
from collections import Counter, defaultdict


def fmt_site(s):
    lines = [f"- `{s['address']}` in **{s['caller_function']}** "
             f"(fn @ {s.get('caller_address') or '?'})"]
    for w in s.get("window", []):
        refs = ""
        if w.get("refs"):
            refs = "  ; refs: " + ", ".join(f"`{r}`" for r in w["refs"])
        lines.append(f"  - `{w['addr']}` {w['text']}{refs}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("json")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args()

    d = json.load(open(args.json))
    imports = d.get("imports", [])

    total_sites = sum(e.get("call_site_count", 0) for e in imports)
    by_caller = defaultdict(list)
    for e in imports:
        for s in e.get("call_sites", []):
            by_caller[s["caller_function"]].append((e["function"], s))

    out = []
    out.append("# XMem / UMA import call-site inventory — game_scarlett_master.exe v1.0.2.1\n")
    out.append(f"Generated from Ghidra 12.x extraction ({d.get('generated', '?')}) "
               f"on program `{d.get('program', '?')}`.\n")
    out.append("Method: full auto-analysis of the PE, then a postScript that resolves every\n"
               "reference to each UMA-relevant import stub (xmem.dll, d3d12_xs.dll, xg_xs.dll,\n"
               "XboxBvhBuilder.dll, xapu.dll) and captures up to 24 preceding instructions as\n"
               "rendered disassembly. `ref_counts` includes non-call reference types\n"
               "(function-pointer / data uses). Windows stop at control flow.\n")

    out.append("## Summary\n")
    out.append("| Import | DLL | Call sites | Other refs (type:count) |")
    out.append("|---|---|---|---|")
    for e in imports:
        rc = dict(e.get("ref_counts", {}))
        calls = rc.pop("UNCONDITIONAL_CALL", 0) + rc.pop("COMPUTED_CALL", 0)
        other = ", ".join(f"{k}:{v}" for k, v in sorted(rc.items())) or "—"
        out.append(f"| `{e['function']}` | {e['dll']} | {e.get('call_site_count', 0)} | {other} |")
    out.append("")
    out.append(f"**Total call sites: {total_sites}** across {len(imports)} imports, "
               f"{len(by_caller)} distinct caller functions.\n")

    # callers that touch multiple UMA APIs or many sites — likely subsystem hubs
    out.append("## Caller hotspots (functions calling into >=2 UMA imports or >=5 sites)\n")
    hub = []
    for fn, sites in by_caller.items():
        apis = {f for f, _ in sites}
        if len(apis) >= 2 or len(sites) >= 5:
            hub.append((fn, len(sites), sorted(apis)))
    hub.sort(key=lambda x: -x[1])
    if hub:
        out.append("| Caller function | Sites | UMA APIs touched |")
        out.append("|---|---|---|")
        for fn, n, apis in hub[:50]:
            out.append(f"| `{fn}` | {n} | {', '.join('`%s`' % a for a in apis)} |")
    else:
        out.append("(none)")
    out.append("")

    # full listing grouped by caller
    out.append("## Full call-site listing (by caller function)\n")
    for fn in sorted(by_caller, key=lambda f: -len(by_caller[f])):
        sites = by_caller[fn]
        apis = sorted({f for f, _ in sites})
        out.append(f"### `{fn}` — {len(sites)} site(s); APIs: {', '.join('`%s`' % a for a in apis)}\n")
        for api, s in sorted(sites, key=lambda x: (x[1]["address"], x[0])):
            out.append(fmt_site(s))
            out.append("")

    with open(args.output, "w") as f:
        f.write("\n".join(out))
    print(f"wrote {args.output}: {len(imports)} imports, {total_sites} call sites, "
          f"{len(by_caller)} callers")


if __name__ == "__main__":
    main()
