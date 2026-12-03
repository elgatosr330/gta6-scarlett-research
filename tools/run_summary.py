#!/usr/bin/env python3
"""Summarize leonida game-run logs for A/B comparison (perf-optimization-plan.md).

Usage:
  python3 tools/run_summary.py LOG [LOG ...] [--csv OUT]

For each log it prints:
  - startup pipeline-library state (loaded / empty / rejected / create-failed)
  - a per-window FPS timeline, world vs UI phase
  - aggregate frame-time stats over the world windows
  - draw drops (drawn < draws = host pipelines not ready when the draw ran)
  - host-pipeline make count and peak make rate

With two or more logs it ends with a side-by-side comparison table.
The logs are leonida's own tracing output (ANSI colors stripped on the fly),
e.g. the file launch_tuned.sh writes to game_run_tuned.log. No game content
is read; this only parses our runner's log lines.

Stdlib only, so it runs anywhere Python 3 does.
"""

import argparse
import csv
import re
import sys
from datetime import datetime

ANSI = re.compile(r"\x1b\[[0-9;]*m")

FRAME_TIME_RE = re.compile(
    r"frame times over ([\d.]+) s, (\d+) frames: median ([\d.]+) ms,"
    r" 95th percentile ([\d.]+), 99th ([\d.]+), longest ([\d.]+);"
    r" (\d+) over 100 ms, (\d+) over 1 s;"
    r" host pipelines (\d+) queued or being made, ([\d.]+) made a second"
)

FRAME_PRESENTED_RE = re.compile(
    r"frame presented .*?frame=(\d+) draws=(\d+) drawn=(\d+)"
    r" dispatches=(\d+) dispatched=(\d+)"
)

LIB_LOADED_RE = re.compile(r"host pipeline library loaded.*?bytes=(\d+)")
LIB_EMPTY_RE = re.compile(r"no host pipeline library yet; starting an empty one")
LIB_REJECTED_RE = re.compile(r"host pipeline library rejected")
LIB_CREATE_FAIL_RE = re.compile(r"host pipeline library could not be created")

# A world frame draws hundreds of things; the UI draws tens. `frame presented`
# is a cumulative counter printed every ~256 frames, so in a slow world phase
# it goes quiet for minutes — but once the world starts (the first line with
# >= threshold draws) it stays started until quit, so everything after that
# timestamp counts as world. UI only ever comes before.
WORLD_DRAW_THRESHOLD = 100


def ts(line):
    """ISO timestamp at the start of a tracing line, or None."""
    m = re.match(r"(\d{4}-\d{2}-\d{2}T[\d:.]+Z)", line)
    if not m:
        return None
    try:
        return datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(path):
    windows = []      # frametime lines, in order
    presented = []    # (time, frame_no, draws, drawn)
    lib_state = "unknown"
    lib_bytes = 0
    with open(path, errors="replace") as f:
        for line in f:
            line = ANSI.sub("", line)
            t = ts(line)
            m = FRAME_TIME_RE.search(line)
            if m:
                windows.append({
                    "t": t,
                    "dur_s": float(m.group(1)),
                    "frames": int(m.group(2)),
                    "median_ms": float(m.group(3)),
                    "p95_ms": float(m.group(4)),
                    "p99_ms": float(m.group(5)),
                    "longest_ms": float(m.group(6)),
                    "over_100ms": int(m.group(7)),
                    "over_1s": int(m.group(8)),
                    "queued": int(m.group(9)),
                    "made_per_s": float(m.group(10)),
                })
                continue
            m = FRAME_PRESENTED_RE.search(line)
            if m:
                presented.append((t, int(m.group(1)), int(m.group(2)), int(m.group(3))))
                continue
            if LIB_LOADED_RE.search(line):
                lib_state = "loaded"
                lib_bytes = int(LIB_LOADED_RE.search(line).group(1))
            elif LIB_EMPTY_RE.search(line):
                lib_state = "empty"
            elif LIB_REJECTED_RE.search(line):
                lib_state = "rejected"
            elif LIB_CREATE_FAIL_RE.search(line):
                lib_state = "create-failed"

    # Phase classification. The UI is locked at the title's 60 fps (16.7 ms)
    # but also draws things, so draw counts alone cannot separate it from the
    # world. The playable world is recognized from the end of the run: walk
    # back while a window looks like a running world — nothing being made,
    # frames moving at a playable rate, and not the locked 60 fps UI.
    steady = []
    for w in reversed(windows):
        fps = w["frames"] / w["dur_s"] if w["dur_s"] else 0.0
        if w["made_per_s"] < 1.0 and w["median_ms"] > 25.0 and fps >= 1.0:
            steady.append(w)
        else:
            break
    steady.reverse()
    steady_ids = {id(w) for w in steady}
    for w in windows:
        fps = w["frames"] / w["dur_s"] if w["dur_s"] else 0.0
        if id(w) in steady_ids:
            w["phase"] = "steady"
        elif w["made_per_s"] >= 1.0:
            w["phase"] = "loading"   # host pipelines still being made
        elif w["median_ms"] > 25.0 and fps < 1.0:
            w["phase"] = "streaming"  # world assets landing, nothing to draw yet
        else:
            w["phase"] = "ui"         # boot + menus (locked 60 fps)
        w["max_draws"] = 0

    # Draw drops over the whole run.
    total_draws = sum(d for (_t, _f, d, dr) in presented)
    total_drawn = sum(dr for (_t, _f, d, dr) in presented)
    peak_drop_frame = 0
    peak_drop = 0
    for (pt, fn, draws, drawn) in presented:
        drop = draws - drawn
        if drop > peak_drop:
            peak_drop = drop
            peak_drop_frame = fn

    return {
        "path": path,
        "windows": windows,
        "lib_state": lib_state,
        "lib_bytes": lib_bytes,
        "total_draws": total_draws,
        "total_drawn": total_drawn,
        "peak_drop": peak_drop,
        "peak_drop_frame": peak_drop_frame,
    }


def phase_stats(r, want):
    """Aggregate frame-time stats over one phase: 'steady' (the running world),
    'loading' (host pipelines still being made), 'streaming' (assets landing,
    nothing drawable yet), or 'ui'."""
    ws = [w for w in r["windows"] if w["phase"] == want]
    if not ws:
        return None
    frames = sum(w["frames"] for w in ws)
    dur = sum(w["dur_s"] for w in ws)
    # Weighted medians are not recoverable from the log; report the median of
    # window medians (each window is ~5 s, so this is a fair summary).
    meds = sorted(w["median_ms"] for w in ws)
    p95s = sorted(w["p95_ms"] for w in ws)

    def mid(xs):
        return xs[len(xs) // 2] if xs else 0.0

    return {
        "windows": len(ws),
        "frames": frames,
        "dur_s": dur,
        "fps": frames / dur if dur else 0.0,
        "median_ms": mid(meds),
        "p95_ms": mid(p95s),
        "longest_ms": max(w["longest_ms"] for w in ws),
        "over_100ms": sum(w["over_100ms"] for w in ws),
        "over_1s": sum(w["over_1s"] for w in ws),
    }


def print_one(r):
    print(f"== {r['path']}")
    lib = r["lib_state"]
    if lib == "loaded":
        lib += f" ({r['lib_bytes'] / 1048576:.0f} MB)"
    print(f"   pipeline library at startup: {lib}")

    s_steady = phase_stats(r, "steady")
    s_load = phase_stats(r, "loading")
    s_stream = phase_stats(r, "streaming")
    if not s_steady:
        print("   steady world: none (the run ended before the world was running)")
    else:
        print(
            f"   steady world: {s_steady['fps']:.1f} fps over {s_steady['dur_s']:.0f} s "
            f"({s_steady['windows']} windows); median {s_steady['median_ms']:.1f} ms, "
            f"p95 {s_steady['p95_ms']:.1f} ms, longest {s_steady['longest_ms']:.0f} ms; "
            f"{s_steady['over_100ms']} frames >100 ms, {s_steady['over_1s']} >1 s"
        )
    if s_load:
        print(f"   pipeline load: {s_load['fps']:.1f} fps over {s_load['dur_s']:.0f} s ({s_load['windows']} windows)")
    if s_stream:
        print(f"   streaming (nothing drawable): {s_stream['dur_s']:.0f} s ({s_stream['windows']} windows)")

    drops = r["total_draws"] - r["total_drawn"]
    pct = 100.0 * drops / r["total_draws"] if r["total_draws"] else 0.0
    print(
        f"   draws: {r['total_drawn']}/{r['total_draws']} landed "
        f"({drops} dropped, {pct:.1f}%); peak drop {r['peak_drop']} at frame {r['peak_drop_frame']}"
    )
    peak_make = max((w["made_per_s"] for w in r["windows"]), default=0.0)
    print(f"   peak pipeline make rate: {peak_make:.1f}/s")

    # Timeline: one mark per ~5 s window — S steady world, L pipeline load,
    # s streaming, . ui/boot.
    marks = {"steady": "S", "loading": "L", "streaming": "s", "ui": "."}
    tl = []
    for w in r["windows"]:
        fps = w["frames"] / w["dur_s"] if w["dur_s"] else 0.0
        tl.append(f"{marks[w['phase']]}{fps:5.1f}")
    print("   timeline (per ~5 s window): " + " ".join(tl))
    print()


def compare(results):
    print("== comparison")
    header = f"{'metric':<28}" + "".join(f"{i + 1}:{r['path'].split('/')[-1][:24]:>26}" for i, r in enumerate(results))
    print(header)

    def row(name, fmt, get):
        vals = []
        for r in results:
            v = get(r)
            vals.append(fmt(v) if v is not None else "-")
        print(f"{name:<28}" + "".join(f"{v:>26}" for v in vals))

    row("library at startup", str, lambda r: r["lib_state"])
    row("steady world fps", "{:.1f}", lambda r: (phase_stats(r, "steady") or {}).get("fps"))
    row("steady median ms", "{:.1f}", lambda r: (phase_stats(r, "steady") or {}).get("median_ms"))
    row("steady p95 ms", "{:.1f}", lambda r: (phase_stats(r, "steady") or {}).get("p95_ms"))
    row("frames >100 ms (steady)", "{:.0f}", lambda r: (phase_stats(r, "steady") or {}).get("over_100ms"))
    row("load fps", "{:.1f}", lambda r: (phase_stats(r, "loading") or {}).get("fps"))
    row("draws dropped", "{:.0f}", lambda r: r["total_draws"] - r["total_drawn"])
    row("peak drop per frame", "{:.0f}", lambda r: r["peak_drop"])
    row(
        "peak make rate /s",
        "{:.1f}",
        lambda r: max((w["made_per_s"] for w in r["windows"]), default=None),
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--csv", help="write per-window rows to this CSV")
    args = ap.parse_args()

    results = [parse(p) for p in args.logs]
    for r in results:
        print_one(r)
    if len(results) > 1:
        compare(results)

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["log", "t", "phase", "dur_s", "frames", "fps",
                        "median_ms", "p95_ms", "longest_ms", "made_per_s", "max_draws"])
            for r in results:
                for win in r["windows"]:
                    fps = win["frames"] / win["dur_s"] if win["dur_s"] else 0.0
                    w.writerow([r["path"], win["t"].isoformat() if win["t"] else "",
                                win["phase"], f"{win['dur_s']:.1f}", win["frames"],
                                f"{fps:.2f}", f"{win['median_ms']:.1f}",
                                f"{win['p95_ms']:.1f}", f"{win['longest_ms']:.1f}",
                                f"{win['made_per_s']:.2f}", win["max_draws"]])
        print(f"csv: {args.csv}")


if __name__ == "__main__":
    main()
