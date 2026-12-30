#!/usr/bin/env python3
"""instrument-state backtest — do the gauges/dims carry forward-return
information, or are they decoration?

Point-in-time replay: for each weekly asof in the overlap window of all
autonomous feeds, recompute dims (impulses decayed), gauges, then
measure rank correlation (Spearman IC) vs forward XAU/USD returns at
+5/+20 trading days. domestic_premium excluded (no history; would need
network per point).

Honest gate per program rules: report IC + sign-hit-rate, no claims —
anything promising still has to survive cost+FDR+tournament before it
is a "signal". Output: out/backtest-<date>.json + .md
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import state as S  # noqa: E402

DATA = S.DATA
OUT = HERE / "out"
START = date(2021, 2, 1)          # sentiment feed starts 2021-01
STEP_DAYS = 7                     # weekly grid (calendar)
FWD = {"5d": 5, "20d": 20}        # trading-day horizons


def preload():
    """Load all CSVs once; monkeypatch state.load_csv to serve them."""
    frames = {}
    for f in DATA.glob("*.csv"):
        df = pd.read_csv(f)
        for c in df.columns:
            if c in ("date", "report_date"):
                df[c] = pd.to_datetime(df[c])
        frames[f.stem] = df
    orig = S.load_csv

    def cached(name, **kw):
        df = frames.get(name)
        if df is None:
            return orig(name, **kw)
        return df.copy()
    S.load_csv = cached
    return frames


def main():
    frames = preload()
    S.domestic_premium = lambda *a, **k: {}  # no history — skip dim
    dims_cfg = yaml.safe_load((HERE / "dimensions.yaml").read_text())

    xau = frames["xau_usd"].set_index("date")["close"].sort_index()
    xau = xau[~xau.index.duplicated()]

    # impulse feed once over full window
    since = START
    catalog = Path(__import__("os").environ.get(
        "INSTRUMENT_CATALOG", S.REPO / "experiments"))
    imps = S.load_impulses(
        S.EVENT_STORE, since,
        catalog if catalog.is_dir() else None)
    imps_cfg = yaml.safe_load((HERE / "impulses.yaml").read_text())
    imps += S.derive_impulses(
        imps_cfg.get("derived"), xau.index[-1].date(), since)
    print(f"impulse candidates in window: {len(imps)}")

    # weekly asof grid; need +20 trading days of xau after asof
    dates = []
    d = START
    last_xau = xau.index[-1].date() - timedelta(days=45)
    while d <= last_xau:
        if d.weekday() < 5:
            dates.append(d)
        d += timedelta(days=STEP_DAYS)

    rows = []
    for i, asof in enumerate(dates):
        auto = S.autonomous_dims(dims_cfg, asof)
        dims, _ = S.apply_impulses(auto, imps, asof)
        g = S.gauges(dims)
        # forward returns in trading days
        fut = xau[xau.index.date > asof]
        if len(fut) < FWD["20d"]:
            continue
        base = float(xau[xau.index.date <= asof].iloc[-1])
        rec = {"date": asof.isoformat(), **{f"g_{k}": v for k, v in g.items()}}
        for k, n in FWD.items():
            rec[f"fwd_{k}"] = float(fut.iloc[n - 1] / base - 1)
        for k, d_ in dims.items():
            rec[f"d_{k}"] = d_["value"]
        rows.append(rec)
        if (i + 1) % 50 == 0:
            print(f"  {i+1}/{len(dates)}")

    df = pd.DataFrame(rows).dropna()
    print(f"samples: {len(df)}  window {df['date'].iloc[0]}.."
          f"{df['date'].iloc[-1]}")

    def spearman(a, b):
        return float(pd.Series(a).corr(pd.Series(b), method="spearman"))

    def pearson(a, b):
        return float(pd.Series(a).corr(pd.Series(b), method="pearson"))

    feats = [c for c in df.columns if c.startswith(("g_", "d_"))]
    results = {}
    for feat in feats:
        results[feat] = {}
        for hz in FWD:
            y = df[f"fwd_{hz}"]
            ic = spearman(df[feat], y)
            icp = pearson(df[feat], y)
            # sign hit-rate: does +feat align with +return?
            hit = float(((df[feat] > 0) == (y > 0)).mean())
            results[feat][hz] = {
                "spearman": round(ic, 4), "pearson": round(icp, 4),
                "sign_hit": round(hit, 3), "n": int(len(df))}

    # naive benchmark: |fwd| base rate + autocorr of xau 5d
    summ = {"window": [df["date"].iloc[0], df["date"].iloc[-1]],
            "n": int(len(df)),
            "fwd5_mean": round(float(df.fwd_5d.mean()), 5),
            "fwd20_mean": round(float(df.fwd_20d.mean()), 5)}

    OUT.mkdir(exist_ok=True)
    payload = {"summary": summ, "ic": results,
               "note": "descriptive IC only — no cost/FDR/tournament "
                       "gates applied; |IC|>~0.05 at n~300 is weak evidence"}
    (OUT / f"backtest-{date.today().isoformat()}.json").write_text(
        json.dumps(payload, indent=1))

    L = [f"# instrument-state backtest — {date.today().isoformat()}",
         f"window {summ['window'][0]} → {summ['window'][1]} "
         f"(n={summ['n']}, weekly)", "",
         "| feature | IC 5d | IC 20d | hit5 | hit20 |",
         "|---|---|---|---|---|"]
    for feat in sorted(results,
                       key=lambda f: -abs(results[f]["5d"]["spearman"])):
        r = results[feat]
        L.append(f"| {feat} | {r['5d']['spearman']:+.3f} | "
                 f"{r['20d']['spearman']:+.3f} | {r['5d']['sign_hit']:.2f} "
                 f"| {r['20d']['sign_hit']:.2f} |")
    md = "\n".join(L)
    (OUT / f"backtest-{date.today().isoformat()}.md").write_text(md)
    print("\n" + md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
