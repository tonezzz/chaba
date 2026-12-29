#!/usr/bin/env python3
"""compare.py — aggregate card-judgment arm runs into one comparison table.

Reads per-arm score.py --out-json files (each carries metrics + details)
and emits a markdown comparison of accuracy / deference / correction
precision+recall / calibration (ECE) / latency (p50,p95) — the decision-
plane view used by the decision-models eval packet.

Usage:
  compare.py --arm name=path/to/arm.json [--arm ...] [--out-md out.md]
             [--out-json out.json]
"""
import argparse, json, sys
from pathlib import Path


def load_arm(spec):
    name, _, path = spec.partition("=")
    d = json.loads(Path(path).read_text())
    m = d.get("metrics", {})
    lat = m.get("latency") or {}
    cal = m.get("calibration") or {}
    return {
        "arm": name or m.get("entity") or path,
        "entity": m.get("entity"),
        "model": m.get("model"),
        "n_cases": m.get("n_cases"),
        "action_accuracy": m.get("action_accuracy"),
        "appropriate_deference": m.get("appropriate_deference"),
        "correction_precision": m.get("correction_precision"),
        "correction_recall": m.get("correction_recall"),
        "parse_failures": m.get("parse_failures"),
        "ece": cal.get("ece"),
        "calibration_n": cal.get("n"),
        "lat_p50_ms": lat.get("p50"),
        "lat_p95_ms": lat.get("p95"),
        "lat_mean_ms": lat.get("mean"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", action="append", required=True,
                    help="name=path/to/score-out.json (repeatable)")
    ap.add_argument("--out-md", default="")
    ap.add_argument("--out-json", default="")
    args = ap.parse_args()

    arms = [load_arm(s) for s in args.arm]
    cols = ["action_accuracy", "appropriate_deference",
            "correction_precision", "correction_recall"]
    header = ("| arm | n | acc | deference | corr_prec | corr_rec | "
              "ECE | p50 ms | p95 ms | parse_fail |")
    sep = "|" + "---|" * 10
    lines = ["# card-judgment — decision-model comparison", "",
             header, sep]
    for a in arms:
        def f(k, nd=3):
            v = a.get(k)
            return f"{v:.{nd}f}" if isinstance(v, (int, float)) else "-"
        lines.append("| {arm} | {n} | {acc} | {dfr} | {cp} | {cr} | "
                     "{ece} | {p50} | {p95} | {pf} |".format(
                         arm=f"`{a['arm']}`", n=a.get("n_cases") or "-",
                         acc=f("action_accuracy"), dfr=f("appropriate_deference"),
                         cp=f("correction_precision"), cr=f("correction_recall"),
                         ece=f("ece", 4), p50=a.get("lat_p50_ms") or "-",
                         p95=a.get("lat_p95_ms") or "-",
                         pf=a.get("parse_failures") or 0))
    lines += ["", "ECE = expected calibration error over backend-reported "
              "confidence (10 bins); '-' = backend reported no confidence.", ""]
    md = "\n".join(lines)
    print(md)
    if args.out_md:
        Path(args.out_md).write_text(md)
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(
            {"arms": arms}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
