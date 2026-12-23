#!/usr/bin/env python3
"""MAI proxy v2: liquidity-tiered baskets + turnover-weighted variant."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
BASKET = HERE / "basket"
DATA = HERE.parents[1] / "experiments/gold-thb-usd-causality/data"


def main():
    mai = pd.read_csv(DATA / "mai.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float)
    closes, turns = {}, {}
    for f in sorted(BASKET.glob("*.csv")):
        t = f.stem
        if t in ("MAI", "SET", "SET50", "TDEX", "BMSCG", "BSET100", "1DIV"):
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        closes[t] = df["close"].astype(float)
        turns[t] = df["close"].astype(float) * df["volume"].astype(float)
    panel = pd.DataFrame(closes).sort_index()
    rets = panel.pct_change()
    T = pd.DataFrame(turns).sort_index()
    med_turn = T.median()

    variants = {}
    # EW all matched members
    variants["ew_all"] = (panel.columns.tolist(), "ew")
    # liquidity tiers by median daily turnover
    for thr_m in (1.0, 2.0, 5.0):
        names = med_turn[med_turn >= thr_m * 1e6].index.tolist()
        variants[f"ew_turnover>={thr_m}M"] = (names, "ew")
    # top-36 by turnover (>=2M count)
    top36 = med_turn.sort_values(ascending=False).head(36).index.tolist()
    variants["ew_top36_turnover"] = (top36, "ew")
    # turnover-weighted all (cap proxy)
    variants["tw_all"] = (panel.columns.tolist(), "tw")
    # turnover-weighted liquid (>2M)
    liq = med_turn[med_turn >= 2e6].index.tolist()
    variants["tw_liq>2M"] = (liq, "tw")

    out = {"n_stocks": len(closes),
           "med_turnover_mthb_all": round(float(med_turn.median() / 1e6), 3),
           "variants": {}}
    idx = pd.DataFrame({"mai": mai})
    series = {}
    for name, (cols, mode) in variants.items():
        if not cols:
            continue
        sub_px = panel[cols]
        sub_rt = rets[cols]
        if mode == "ew":
            r = sub_rt.mean(axis=1)
        else:
            w = T[cols].median().clip(lower=0)
            w = w / w.sum()
            r = (sub_rt * w).sum(axis=1, min_count=max(3, len(cols) // 4))
        lvl = (1 + r.fillna(0)).cumprod()
        series[name] = lvl
        j = pd.DataFrame({"mai": mai, "p": lvl}).dropna().loc["2015-01-01":]
        j = j[j.index <= "2026-12-14"]
        rm, rp = j["mai"].pct_change().dropna(), j["p"].pct_change().dropna()
        both = pd.concat([rm.rename("m"), rp.rename("p")], axis=1).dropna()
        rm, rp = both["m"], both["p"]
        corr = float(rm.corr(rp))
        te = float((rp - rm).std() * np.sqrt(252))
        beta = float(np.cov(rm, rp)[0, 1] / np.var(rm))
        out["variants"][name] = {
            "n_names": len(cols),
            "corr_daily": round(corr, 4),
            "te_ann_pct": round(te * 100, 2),
            "beta": round(beta, 3),
            "r2": round(corr ** 2, 3),
            "basket_ret_pct": round(float(lvl.loc[j.index[-1]] /
                                      lvl.loc[j.index[0]] - 1) * 100, 2),
            "mai_ret_pct": round(float(mai.loc[j.index[-1]] /
                                     mai.loc[j.index[0]] - 1) * 100, 2),
        }
    for name, lvl in series.items():
        s = lvl.loc["2015-01-01":].dropna()
        s = s / s.iloc[0] * 100
        s.to_csv(HERE / f"{name.replace('>=','gt').replace('<','lt').replace('/','_')}_index.csv")
    print(json.dumps(out, indent=1))
    (HERE / "proxy_stats2.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
