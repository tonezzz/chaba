#!/usr/bin/env python3
"""backtest_qc.py — standard QC battery for trade-ledger backtests
(BEN-2588 lesson-d938ec42649b institutionalized).

Runs the checks that caught the MAI dual-mom and BTS mirages before
any edge number gets cited or a lane gets sized:

  1. ex-best-trade mean (best 1 / 5 / 10 removed) — outlier dependence
  2. cost stress — mean/win/PF at 0.15/0.30/0.60/1.00% RT
  3. index-regime split — entry-date index above/below SMA200
  4. era split — edge decay across decades
  5. per-name concentration — top5 P&L share + HHI
  6. reason split — which exit mechanism earns/pays

Input: JSONL trades, one per line, fields (all but variant/ticker/
entry_date/ret_* optional and auto-detected):
  variant, ticker, entry_date, exit_date, ret_gross_pct,
  ret_net_pct, days, reason, open

Usage:
  .venv/bin/python live/backtest_qc.py --trades PATH \
      [--index PATH] [--live-since YYYY-MM-DD] [--out PATH]

Index CSV needs columns: date,close (SET50 regime benchmark).
"""
from __future__ import annotations

import argparse
import bisect
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd


def load_trades(path):
    rows = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        if d.get("open"):
            continue
        net = d.get("ret_net_pct", d.get("net_pct"))
        gross = d.get("ret_gross_pct", d.get("gross_pct"))
        if net is None or gross is None:
            continue
        rows.append({
            "variant": d.get("variant", "ALL"),
            "ticker": d.get("ticker", "?"),
            "entry": str(d.get("entry_date", ""))[:10],
            "net": float(net),
            "gross": float(gross),
            "days": d.get("days"),
            "reason": d.get("reason", "?"),
        })
    return rows


def load_regime(index_path):
    df = pd.read_csv(index_path, parse_dates=["date"]
                     ).set_index("date")["close"].astype(float).sort_index()
    above = (df > df.rolling(200).mean()).values.astype(float)
    dates = df.index.values

    def regime(d):
        i = bisect.bisect_right(dates, np.datetime64(d)) - 1
        return bool(above[i]) if i >= 0 else None
    return regime


def era_of(entry):
    try:
        y = int(entry[:4])
    except Exception:
        return "unknown"
    return ("<=2005" if y <= 2005 else "2006-15" if y <= 2015
            else "2016-25" if y <= 2025 else "2026+")


def pf_of(net):
    net = np.asarray(net, dtype=float)
    w, l = net[net > 0].sum(), net[net < 0].sum()
    return float("inf") if l == 0 else float(w / -l)


def qc_variant(ts, regime_fn, costs, live_since):
    net = np.array([t["net"] for t in ts])
    gross = np.array([t["gross"] for t in ts])
    L = []
    L.append(f"### `{ts[0]['variant']}` — n={len(ts)}  "
             f"{min(t['entry'] for t in ts)}..{max(t['entry'] for t in ts)}")
    days = [t["days"] for t in ts if t["days"] is not None]
    L.append(f"mean net **{net.mean():+.3f}%**  med {np.median(net):+.3f}%  "
             f"win {100 * (net > 0).mean():.1f}%  PF {pf_of(net):.2f}"
             + (f"  avg_days {np.mean(days):.0f}" if days else ""))
    # 1. ex-best
    srt = np.sort(net)
    keeps = []
    for k in (1, 5, 10):
        if len(srt) > k:
            keeps.append(f"ex-best{k} {srt[:-k].mean():+.3f}% "
                         f"({100 * srt[:-k].mean() / net.mean():.0f}% kept)")
    L.append("**outlier check:** " + " | ".join(keeps))
    # 2. cost stress
    L.append("| cost RT | mean% | win% | PF |")
    L.append("|---|---|---|---|")
    for c in costs:
        n2 = gross - c
        L.append(f"| {c:.2f}% | {n2.mean():+.3f} | "
                 f"{100 * (n2 > 0).mean():.1f} | {pf_of(n2):.2f} |")
    # 3. regime split
    if regime_fn:
        for reg in (True, False):
            rs = np.array([t["net"] for t in ts
                           if regime_fn(t["entry"]) == reg])
            if len(rs):
                L.append(f"idx_{'above' if reg else 'below'}: "
                         f"n={len(rs)} mean {rs.mean():+.3f}% "
                         f"win {100 * (rs > 0).mean():.1f}%")
    # 4. era split
    eras = defaultdict(list)
    for t in ts:
        eras[era_of(t["entry"])].append(t["net"])
    L.append("| era | n | mean% | win% |")
    L.append("|---|---|---|---|")
    for e in ("<=2005", "2006-15", "2016-25", "2026+", "unknown"):
        if e in eras:
            a = np.array(eras[e])
            L.append(f"| {e} | {len(a)} | {a.mean():+.3f} | "
                     f"{100 * (a > 0).mean():.1f} |")
    # 5. per-name concentration
    pnl = defaultdict(float)
    cnt = defaultdict(int)
    for t in ts:
        pnl[t["ticker"]] += t["net"]
        cnt[t["ticker"]] += 1
    tot = sum(pnl.values())
    items = sorted(pnl.items(), key=lambda x: -x[1])
    top5 = sum(v for _, v in items[:5]) / tot if tot > 0 else float("nan")
    hhi = sum((v / tot) ** 2 for v in pnl.values()) if tot > 0 else 0
    L.append(f"names={len(pnl)} total_net={tot:+.0f}% "
             f"top5_share={100 * top5:.0f}% HHI={hhi:.3f}")
    L.append("best: " + "; ".join(
        f"{k} {v:+.0f}%(n={cnt[k]})" for k, v in items[:5]))
    L.append("worst: " + "; ".join(f"{k} {v:+.0f}%" for k, v in items[-5:]))
    # 6. reason split
    rsn = defaultdict(list)
    for t in ts:
        rsn[t["reason"]].append(t["net"])
    if len(rsn) > 1:
        L.append("reasons: " + "; ".join(
            f"{k} n={len(v)} mean {np.mean(v):+.3f}%"
            for k, v in sorted(rsn.items())))
    # live cohort
    if live_since:
        live = [t["net"] for t in ts if t["entry"] >= live_since]
        L.append(f"live cohort >={live_since}: n={len(live)}"
                 + (f" mean {np.mean(live):+.3f}%" if live else ""))
    # verdict flags
    keep5 = (srt[:-5].mean() / net.mean()) if len(srt) > 5 and net.mean() else 0
    c06 = gross - 0.60
    flags = []
    flags.append("exbest5 " + ("PASS" if keep5 >= 0.7 else "FAIL"))
    flags.append("cost0.6 " + ("PASS" if c06.mean() > 0 else "FAIL"))
    L.append("**QC flags:** " + " | ".join(flags))
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", required=True)
    ap.add_argument("--index", default=None)
    ap.add_argument("--live-since", default=None)
    ap.add_argument("--costs", default="0.15,0.30,0.60,1.00")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    trades = load_trades(args.trades)
    if not trades:
        print("no usable trades", file=sys.stderr)
        return 1
    regime_fn = load_regime(args.index) if args.index else None
    costs = [float(c) for c in args.costs.split(",")]

    by_var = defaultdict(list)
    for t in trades:
        by_var[t["variant"]].append(t)

    L = [f"# Backtest QC — {Path(args.trades).name}", "",
         f"{len(trades)} closed trades, {len(by_var)} variant(s). "
         "Battery: ex-best outlier check, cost stress, regime/era "
         "splits, per-name concentration (lesson-d938ec42649b).", ""]
    for v in sorted(by_var):
        L.append(qc_variant(by_var[v], regime_fn, costs, args.live_since))

    md = "\n".join(L)
    if args.out:
        Path(args.out).write_text(md)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
