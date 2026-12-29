#!/usr/bin/env python3
"""Summarize nestcode eval results-*.jsonl into per-arm metrics.

Usage: python3 evals/nestcode/summarize.py results-rust-p0-a.jsonl [more.jsonl]

Metrics per (arm, stage1, stage2, tier):
  n, first_pass_ok rate, final_ok rate, mean/median fix_iters,
  mean stage2_calls, mean total_latency_s, mean tokens_in/out,
  verify.check distribution.
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict


def pct(a, b):
    return f"{a}/{b} ({100*a/b:.0f}%)" if b else "-"


def main() -> None:
    rows = []
    for path in sys.argv[1:]:
        with open(path) as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    if not rows:
        print("no rows")
        return

    groups = defaultdict(list)
    for r in rows:
        key = (r.get("arm"), r.get("stage1_model"),
               r.get("stage2_model"), r.get("tier") or "-")
        groups[key].append(r)

    print(f"{'arm':6} {'tier':11} {'n':>3} {'1st-pass':>10} {'final':>10} "
          f"{'fix~':>5} {'calls':>5} {'lat_s':>7} {'tok_in':>8} "
          f"{'tok_out':>8}  checks")
    for key in sorted(groups, key=lambda k: (str(k[0]), str(k[3]))):
        arm, s1, s2, tier = key
        g = groups[key]
        n = len(g)
        fp = sum(1 for r in g if r.get("first_pass_ok"))
        fo = sum(1 for r in g if r.get("final_ok"))
        fix = [r.get("fix_iters", 0) for r in g]
        calls = [r.get("stage2_calls", 0) for r in g]
        lat = [r.get("total_latency_s", 0) for r in g]
        tin = [r.get("tokens_in", 0) for r in g]
        tout = [r.get("tokens_out", 0) for r in g]
        checks = defaultdict(int)
        for r in g:
            checks[r.get("verify", {}).get("check", "?")] += 1
        ck = ",".join(f"{k}:{v}" for k, v in sorted(checks.items()))
        print(f"{arm:6} {tier:11} {n:>3} {pct(fp,n):>10} {pct(fo,n):>10} "
              f"{statistics.mean(fix):>5.2f} {statistics.mean(calls):>5.2f} "
              f"{statistics.mean(lat):>7.1f} {int(statistics.mean(tin)):>8} "
              f"{int(statistics.mean(tout)):>8}  {ck}")
        print(f"       s1={s1} s2={s2}")

    # arm-level rollup ignoring tier
    print("\n== arm rollup ==")
    arm_groups = defaultdict(list)
    for r in rows:
        arm_groups[(r.get("arm"), r.get("stage1_model"),
                    r.get("stage2_model"))].append(r)
    for key in sorted(arm_groups, key=lambda k: str(k[0])):
        arm, s1, s2 = key
        g = arm_groups[key]
        n = len(g)
        fp = sum(1 for r in g if r.get("first_pass_ok"))
        fo = sum(1 for r in g if r.get("final_ok"))
        fix = [r.get("fix_iters", 0) for r in g]
        lat = [r.get("total_latency_s", 0) for r in g]
        tin = sum(r.get("tokens_in", 0) for r in g)
        tout = sum(r.get("tokens_out", 0) for r in g)
        print(f"{arm:6} n={n:>3} 1st={pct(fp,n):>10} final={pct(fo,n):>10} "
              f"fix_mean={statistics.mean(fix):.2f} "
              f"fix_total={sum(fix)} lat_mean={statistics.mean(lat):.0f}s "
              f"tok={tin}+{tout}  s1={s1} s2={s2}")


if __name__ == "__main__":
    main()
