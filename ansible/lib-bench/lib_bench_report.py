#!/usr/bin/env python3
"""lib_bench_report — results ledger + summary table for lib-bench.

Scans a directory of per-host result JSONs (written by lib_bench.py on
each bench host, fetched to the controller's ~/lib-bench/results/),
picks the latest run per host, applies each kernel's parity gate
(re-derived for pre-gate result files via lib_bench.KERNELS), and
emits:

  - a markdown summary: per-kernel host x impl median table, winner,
    speedup vs the first (baseline) impl, parity verdicts, and the
    host load / stress context that makes timings comparable;
  - a JSON ledger entry suitable for card comms and the wiki lesson.

Usage:
  python3 lib_bench_report.py [--results-dir DIR] [--md FILE]
      [--ledger FILE] [--snapshot DIR]

  --results-dir  dir of <host>.json results (default ~/lib-bench/results)
  --md           write markdown summary here (default: stdout)
  --ledger       write JSON ledger here (default: alongside --md as
                 ledger.json, or skipped when printing to stdout)
  --snapshot     copy result JSONs + SUMMARY.md + ledger.json into DIR
                 (the reports/lib-bench/<ts>/ ledger layout)
"""
import argparse
import glob
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_bench import KERNELS, gate_parity  # noqa: E402


def load_runs(results_dir):
    """Return {host: (ts, result_dict)} — latest run per host wins."""
    runs = {}
    for path in sorted(glob.glob(os.path.join(results_dir, "*.json"))):
        try:
            with open(path) as f:
                r = json.load(f)
        except Exception:
            continue
        host = r.get("host") or os.path.splitext(os.path.basename(path))[0]
        ts = r.get("ts", "")
        if host not in runs or ts > runs[host][0]:
            runs[host] = (ts, r, path)
    return runs


def timed_impls(kres):
    """{impl: median_s} for impls that actually produced timings."""
    out = {}
    for name, v in (kres.get("impls") or {}).items():
        if isinstance(v, dict) and isinstance(v.get("median_s"), (int, float)):
            out[name] = v["median_s"]
    return out


def parity_of(kid, kres):
    """parity_gate if present (new runs), else re-derive from raw metrics."""
    pg = kres.get("parity_gate")
    if pg:
        return pg
    return gate_parity(KERNELS[kid]["parity"], kres)


def build_report(runs):
    """runs: {host: (ts, result, path)} -> (markdown, ledger)."""
    hosts = sorted(runs)
    kernels = sorted({k for _, r, _ in runs.values()
                      for k in (r.get("kernels") or {})})
    lines = ["# lib-bench fleet results", ""]
    ledger = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "runs": [], "kernels": {}}

    # run context table
    lines.append("## Run context")
    lines.append("")
    lines.append("| host | ts | cpu | load1 | stress | reps |")
    lines.append("|---|---|---|---|---|---|")
    for h in hosts:
        ts, r, _ = runs[h]
        load = (r.get("loadavg") or ["?"] * 3)[0]
        ledger["runs"].append({
            "host": h, "ts": ts, "cpu_model": r.get("cpu_model"),
            "cpu_count": r.get("cpu_count"),
            "loadavg": r.get("loadavg"),
            "stress_workers": r.get("stress_workers", 0),
            "reps": r.get("reps"),
            "source": os.path.basename(runs[h][2]),
        })
        lines.append(
            f"| {h} | {ts} | {r.get('cpu_model', '?')} "
            f"({r.get('cpu_count', '?')}c) | {load} "
            f"| {r.get('stress_workers', 0)} | {r.get('reps', '?')} |")
    lines.append("")

    winners = {}
    for kid in kernels:
        title = KERNELS.get(kid, {}).get("title", kid)
        lines.append(f"## {kid} — {title}")
        lines.append("")
        # collect impl names across hosts (stable order: first-seen)
        impl_order = []
        per_host = {}
        for h in hosts:
            kres = (runs[h][1].get("kernels") or {}).get(kid) or {}
            meds = timed_impls(kres)
            per_host[h] = (kres, meds)
            for i in meds:
                if i not in impl_order:
                    impl_order.append(i)
        if not impl_order:
            lines.append("_no timed impls_")
            lines.append("")
            continue
        hdr = "| host | " + " | ".join(impl_order) + " | winner | parity |"
        lines.append(hdr)
        lines.append("|" + "---|" * (len(impl_order) + 3))
        kled = {"impls": impl_order, "hosts": {}}
        for h in hosts:
            kres, meds = per_host[h]
            cells = []
            for i in impl_order:
                cells.append(f"{meds[i]:.4g}s" if i in meds else "—")
            # winner: fastest timed impl; flag if kernel parity fails
            win = min(meds, key=meds.get) if meds else None
            pg = parity_of(kid, kres)
            ptxt = {True: "pass", False: "FAIL", None: "n/a"}.get(
                pg.get("pass"), "?")
            if pg.get("pass") is False:
                ptxt += " ⚠"
            lines.append(f"| {h} | " + " | ".join(cells)
                         + f" | **{win}** | {ptxt} |")
            kled["hosts"][h] = {
                "medians": meds, "winner": win,
                "parity": pg,
                "note": ("PARITY FAIL — speed without parity is "
                         "useless; do not adopt" if pg.get("pass") is False
                         else None),
            }
            winners.setdefault(kid, {})[h] = win
        lines.append("")
        # speedup of best impl over the first (baseline) impl
        base = impl_order[0]
        sp = []
        for h in hosts:
            meds = per_host[h][1]
            if base in meds and len(meds) > 1:
                best = min(meds.values())
                if best < meds[base]:
                    sp.append(f"{h}: {meds[base] / best:.2f}x")
        if sp:
            lines.append("Fastest impl speedup over baseline (" + base
                         + ") — " + "; ".join(sp) + ".")
            lines.append("")
        ledger["kernels"][kid] = kled

    ledger["winners"] = winners
    return "\n".join(lines) + "\n", ledger


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir",
                    default=os.path.expanduser("~/lib-bench/results"))
    ap.add_argument("--md", default=None,
                    help="markdown output path (default stdout)")
    ap.add_argument("--ledger", default=None,
                    help="JSON ledger path")
    ap.add_argument("--snapshot", default=None,
                    help="dir to copy result JSONs + SUMMARY.md + "
                         "ledger.json into (reports/lib-bench/<ts>/)")
    args = ap.parse_args()

    runs = load_runs(args.results_dir)
    if not runs:
        sys.exit(f"no result JSONs in {args.results_dir}")
    md, ledger = build_report(runs)

    if args.snapshot:
        os.makedirs(args.snapshot, exist_ok=True)
        for _, _, path in runs.values():
            shutil.copy2(path, os.path.join(
                args.snapshot, os.path.basename(path)))
    if args.md:
        with open(args.md, "w") as f:
            f.write(md)
    else:
        sys.stdout.write(md)
    ledger_path = args.ledger or (
        os.path.join(os.path.dirname(args.md), "ledger.json")
        if args.md else None)
    if ledger_path:
        with open(ledger_path, "w") as f:
            json.dump(ledger, f, indent=1)
    if args.snapshot:
        with open(os.path.join(args.snapshot, "SUMMARY.md"), "w") as f:
            f.write(md)
        with open(os.path.join(args.snapshot, "ledger.json"), "w") as f:
            json.dump(ledger, f, indent=1)
    print(f"# {len(runs)} host run(s), {len(ledger['kernels'])} kernel(s)"
          + (f" -> {args.md or args.snapshot}"), file=sys.stderr)


if __name__ == "__main__":
    main()
