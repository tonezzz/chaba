#!/usr/bin/env python3
"""Render study_*.json results -> report markdown tables
(card lab-corporate-political-events). Run after study.py.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

CLASSES = ["exec_change", "product_launch", "ma_announcement",
           "buyback", "rights_issue", "dividend_declaration",
           "no_confidence", "budget_reading"]


def fmt(x, pct=True, nd=2):
    if x is None:
        return "—"
    try:
        if x != x:
            return "—"
    except TypeError:
        return "—"
    return f"{x * 100:+.{nd}f}%" if pct else f"{x:.{nd}f}"


def cell(c, w):
    p = c["p_a"]
    ptxt = f"{p['p_two']:.3f}" if p.get("p_two") is not None else "—"
    pb = c.get("p_b") or {}
    pbtxt = f"{pb['p_two']:.3f}" if pb.get("p_two") is not None else "—"
    return (f"| {w} | {c['n']} | {fmt(c['mean'])} | {fmt(c['median'])} "
            f"| {c['t'] if c['t']==c['t'] else '—'} "
            f"| {ptxt} | {pbtxt} | **{c['verdict']}** |")


def main():
    out = []
    for cls in CLASSES:
        fp = DATA / f"study_{cls}.json"
        if not fp.exists():
            continue
        r = json.load(open(fp))
        out.append(f"\n### {cls} — verdict **{r['verdict']}** "
                   f"(events={r['n_events_store']}, scored={r['n_scored']}"
                   + (f", edge_miss={r['edge_misses']}"
                      if r.get("edge_misses") else "") + ")")
        out.append("")
        out.append("| window | n | mean CAR | median | t | p(A) | p(B) "
                   "| verdict |")
        out.append("|---|---|---|---|---|---|---|---|")
        for c in r["cells"]:
            out.append(cell(c, c["window"]))
        for c in r["cells"]:
            reasons = "; ".join(c.get("reasons") or [])
            pa, pb = c["p_a"], c.get("p_b") or {}
            extra = ""
            if pa.get("pool_mean") is not None:
                extra += (f" poolA μ={pa['pool_mean']*100:+.2f}%"
                          f" σ={pa['pool_std']*100:.2f}%")
            if pb.get("pool_mean") is not None:
                extra += (f" poolB μ={pb['pool_mean']*100:+.2f}%"
                          f" σ={pb['pool_std']*100:.2f}%")
            e = f"e1={fmt(c.get('e1_mean'))} e2={fmt(c.get('e2_mean'))}"
            out.append(f"- `{cls}/{c['window']}`: {e}{extra} — {reasons}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
