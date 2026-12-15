#!/usr/bin/env python3
"""MAI proxy analysis: equal-weight basket + ETF candidates vs MAI index.

Builds daily equal-weight returns from per-ticker siamchart CSVs,
compares to MAI (correlation, tracking error, turnover), then the
dual-mom proxy scorecard is computed separately by proxy_dualmom.py.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
BASKET = HERE / "basket"
DATA = HERE.parents[1] / "experiments/gold-thb-usd-causality/data"


def load_close(path):
    df = pd.read_csv(path, parse_dates=["date"])
    return df.set_index("date")["close"].astype(float)


def load_turnover(path):
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.set_index("date")
    return (df["close"].astype(float) * df["volume"].astype(float))


def main():
    mai = load_close(DATA / "mai.csv")
    files = sorted(BASKET.glob("*.csv"))
    closes = {}
    turns = {}
    for f in files:
        t = f.stem
        if t in ("MAI", "SET", "SET50"):
            continue
        try:
            closes[t] = load_close(f)
            turns[t] = load_turnover(f)
        except Exception as e:
            print("skip", t, e)
    panel = pd.DataFrame(closes).sort_index()
    print("panel:", panel.shape, panel.index[0].date(),
          panel.index[-1].date())

    # per-stock stats
    rets = panel.pct_change()
    med_turn = pd.DataFrame(turns).median()
    n_obs = panel.notna().sum()
    coverage = (n_obs / len(panel)).sort_values(ascending=False)

    # equal-weight basket: mean of stock daily returns where both
    # current and previous close exist (tradable-that-day names only)
    valid = panel.notna() & panel.shift(1).notna()
    ew_ret = rets.where(valid).mean(axis=1)
    ew_idx = (1 + ew_ret.fillna(0)).cumprod()
    ew_idx.name = "ew_all"

    # liquid subset: median daily turnover >= 1M THB and >=60% coverage
    liquid = med_turn[med_turn >= 1e6].index.tolist()
    liquid = [t for t in liquid if coverage.get(t, 0) >= 0.6 * len(panel)]
    ew_liq_ret = rets[liquid].where(
        panel[liquid].notna() & panel[liquid].shift(1).notna()).mean(axis=1)
    ew_liq_idx = (1 + ew_liq_ret.fillna(0)).cumprod()
    ew_liq_idx.name = "ew_liquid"

    # cap-weighted-ish alternative: turnover-weighted? keep EW only.

    idx = pd.DataFrame({"mai": mai}).join(
        ew_idx.rename("ew_all"), how="left").join(
        ew_liq_idx.rename("ew_liquid"), how="left")
    idx = idx.loc["2015-01-01":]

    out = {"n_stocks": len(closes),
           "n_liquid": len(liquid),
           "coverage_median": float(coverage.median()),
           "med_turnover_mthb": float(med_turn.median() / 1e6)}
    for name in ("ew_all", "ew_liquid"):
        sub = idx[["mai", name]].dropna()
        rm, rp = sub["mai"].pct_change(), sub[name].pct_change()
        te = float((rp - rm).std() * np.sqrt(252))
        # beta via cov/var
        beta = float(np.cov(rm, rp)[0, 1] / np.var(rm))
        # tracking vs own B&H
        bh = sub[name].iloc[-1] / sub[name].iloc[0] - 1
        mbh = sub["mai"].iloc[-1] / sub["mai"].iloc[0] - 1
        out[name] = {
            "n_days": int(len(sub)),
            "corr_daily": round(float(rm.corr(rp)), 4),
            "te_ann_pct": round(te * 100, 2),
            "beta": round(beta, 3),
            "r2": round(float(rm.corr(rp)) ** 2, 3),
            "basket_ret_pct": round(float(bh) * 100, 2),
            "mai_ret_pct": round(float(mbh) * 100, 2),
        }
    # ETFs
    for etf in ("TDEX", "BMSCG", "BSET100"):
        p = BASKET / f"{etf}.csv"
        if not p.exists():
            continue
        px = load_close(p)
        sub = pd.DataFrame({"mai": mai, "px": px}).dropna()
        sub = sub.loc["2015-01-01":]
        rm, rp = sub["mai"].pct_change(), sub["px"].pct_change()
        to = turns.get(etf)
        med_to = float(to.median() / 1e6) if to is not None else None
        out[etf] = {
            "corr_daily": round(float(rm.corr(rp)), 4),
            "te_ann_pct": round(float((rp - rm).std() * np.sqrt(252)) * 100, 2),
            "beta": round(float(np.cov(rm, rp)[0, 1] / np.var(rm)), 3),
            "med_turnover_mthb": round(med_to, 2) if med_to else None,
            "first_date": str(px.index[0].date()),
            "ret_pct": round(float(px.iloc[-1] / px.iloc[0] - 1) * 100, 2),
        }
    # save series for dual-mom
    for name in ("ew_all", "ew_liquid"):
        s = idx[name].dropna()
        s = s / s.iloc[0] * 100
        s.to_csv(HERE / f"{name}_index.csv")
    print(json.dumps(out, indent=1))
    (HERE / "proxy_stats.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
