#!/usr/bin/env python3
"""mai_proxy_sleeve.py — build the `mai-proxy-ew` sleeve tape for the
meta-policy chess layer (card trading-meta-policy-chess-layer,
EXPANSION: "MAI proxy" sleeve).

Signal-from-MAI / execute-on-EW-proxy dual momentum — the "realistic
executable version" scored by the god-mai-executable-proxy dispatch
(.dispatch-scratch/mai-proxy/mixed_signal.py semantics, verdict in
proxy-scorecard.json: ew_all_members dualmom_mai_signal_on_proxy
sharpe 0.873 vs proxy-native 0.532):

  * SIGNAL leg = MAI index itself (published daily, observable):
    mom6m = close.pct_change(126) > 0  AND  USDTHB mom6m < 0
    -> go LONG; exit when MAI close < SMA200(MAI).
  * EXEC leg = equal-weight-all-199-members MAI proxy index
    (ew_all_index.csv, siamchart basket, normalized to 100).
  * COST = 0.15%/side on FLAT<->LONG flips (registry convention,
    same as live/set_paper_trade.py D_dual_mom).

Caveat carried from the proxy verdict: the EW basket is thin
(median member turnover ~0.52M THB/day, only ~35 names >= 2M THB/day)
— this is a RESEARCH/mark-only sleeve for the oracle bound and
survivor-correlation, NOT a promotion candidate. No registered
meta-policy rule may select it without a new registry entry + the
liquidity question answered.

Inputs (all gitignored data):
  --data-dir   dir with mai.csv + usd_thb.csv
               (default experiments/gold-thb-usd-causality/data,
               i.e. the shared tier on dispatch hosts)
  --proxy      ew_all_index.csv (date,<index> columns)

Output (--out, default docs/reports/trading-strategy-eval/
sleeve-tapes/mai-proxy-ew/):
  nav.csv        date,nav,invested,gross_short,n_long,n_short,
                 turnover_bps,cost_bps,pos   (sleeve-tapes/v1 schema)
  positions.csv  date,symbol,weight — LONG days only, weight=1.0

Usage:
    python3 experiments/trading-strategy-eval/mai_proxy_sleeve.py \
        --proxy data/mai-proxy/ew_all_index.csv
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_PROXY = REPO / "data" / "mai-proxy" / "ew_all_index.csv"
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "sleeve-tapes" / "mai-proxy-ew")

MOM_N = 126
SMA_N = 200
COST = 0.0015
START = "2015-06-01"
SYMBOL = "MAI_PROXY_EW"


def _load_close(path: Path, col: str | None = None) -> pd.Series:
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    if col is None:
        col = "close" if "close" in df.columns else df.columns[0]
    return df[col].astype(float).sort_index()


def run_mixed(sig_px: pd.Series, exec_px: pd.Series,
              thb: pd.Series, start: str = START):
    """Mixed-signal dual-mom: MAI-index signals, proxy execution.
    Returns (ledger_df, scorecard)."""
    idx = sig_px.index.union(exec_px.index).sort_values()
    df = pd.DataFrame(index=idx)
    df["sig"] = sig_px.reindex(idx, method="ffill")
    df["px"] = exec_px.reindex(idx, method="ffill")
    df["sma200"] = df["sig"].rolling(SMA_N).mean()
    df["mom6m"] = df["sig"].pct_change(MOM_N)
    t = thb.reindex(idx, method="ffill")
    df["thb_mom6m"] = t.pct_change(MOM_N)
    df = df.dropna(subset=["mom6m", "thb_mom6m", "sma200", "px"])

    start_ts = pd.Timestamp(start)
    rows = []
    pos, prev = "FLAT", None
    eq = 1.0
    for d, row in df.iterrows():
        p = float(row["px"])
        if prev is not None and pos == "LONG":
            eq *= p / prev
        if d < start_ts:
            prev = p
            continue
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0:
                pos = "LONG"
                eq *= 1 - COST
        elif float(row["sig"]) < row["sma200"]:
            eq *= 1 - COST
            pos = "FLAT"
        rows.append({"date": str(d.date()), "eq": eq, "pos": pos})
        prev = p
    led = pd.DataFrame(rows)
    eqs = led["eq"].astype(float)
    daily = eqs.pct_change().dropna()
    yrs = len(led) / 252.0
    bench = df["px"] / df["px"].iloc[0]
    bench_at = bench.reindex(
        pd.to_datetime(led["date"])).ffill().bfill()
    bench_ret = float(bench_at.iloc[-1] / bench_at.iloc[0] - 1) \
        if len(bench_at) else np.nan
    score = {
        "window": f"{led['date'].iloc[0]}..{led['date'].iloc[-1]}",
        "total_ret_pct": round(float(eqs.iloc[-1] - 1) * 100, 2),
        "bench_proxy_ret_pct": round(bench_ret * 100, 2),
        "cagr_pct": round(float(eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe_daily": round(float(daily.mean() / daily.std()
                                    * np.sqrt(252)), 3)
        if daily.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "pct_days_long": round(float((led["pos"] == "LONG").mean())
                               * 100, 1),
    }
    return led, score


def emit_tape(led: pd.DataFrame, out: Path):
    """sleeve-tapes/v1 schema: nav.csv all days, positions.csv LONG
    days only (weight=1.0)."""
    out.mkdir(parents=True, exist_ok=True)
    nav_rows, pos_rows = [], []
    prev_pos = None
    for _, r in led.iterrows():
        invested = 1.0 if r["pos"] == "LONG" else 0.0
        flip = prev_pos is not None and invested != prev_pos
        nav_rows.append({
            "date": r["date"], "nav": round(float(r["eq"]), 8),
            "invested": invested, "gross_short": 0.0,
            "n_long": int(invested), "n_short": 0,
            "turnover_bps": 10000.0 if flip else 0.0,
            "cost_bps": 30.0 if flip else 0.0, "pos": r["pos"]})
        if invested > 0:
            pos_rows.append({"date": r["date"], "symbol": SYMBOL,
                             "weight": invested})
        prev_pos = invested
    pd.DataFrame(nav_rows).to_csv(out / "nav.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(out / "positions.csv", index=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA))
    ap.add_argument("--proxy", default=str(DEFAULT_PROXY))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--start", default=START)
    a = ap.parse_args()

    data, proxy, out = Path(a.data_dir), Path(a.proxy), Path(a.out)
    sig = _load_close(data / "mai.csv")
    thb = _load_close(data / "usd_thb.csv")
    exe = _load_close(proxy)          # ew_all_index.csv col "0"

    led, score = run_mixed(sig, exe, thb, a.start)
    emit_tape(led, out)
    score["signal"] = "MAI index mom6m>0 & USDTHB mom6m<0; exit MAI<SMA200"
    score["exec_proxy"] = str(proxy)
    score["caveat"] = ("EW-199 MAI basket is thin (median member "
                       "turnover ~0.52M THB/day) — research/mark-only "
                       "sleeve, NOT a promotion candidate")
    (out / "scorecard.json").write_text(json.dumps(score, indent=1)
                                      + "\n")
    print(json.dumps(score, indent=1))


if __name__ == "__main__":
    main()
