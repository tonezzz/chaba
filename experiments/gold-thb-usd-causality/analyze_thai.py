#!/usr/bin/env python3
"""Thai-assets causality pass for the gold/THB/USD lab.

Daily log-return correlations + Granger/VAR across the macro panel
(XAU, DXY, USD/THB) and the Thai assets collected by live/fetch_funds.py
(K-FIXED-A, K-WPBALANCED fund NAV, TDEX.BK SET50 ETF, SET index family
+ SET share volume). Question under test: does Thai equity/fund flow
lead or lag gold/baht, and does SET volume predict USD/THB?

Run with the lab venv:
    .venv/bin/python analyze_thai.py [--data-dir data]

Outputs: data/thai_assets_results.json (+ printed summary).
Research-only — not a trading signal.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR
from statsmodels.tsa.stattools import grangercausalitytests

ROOT = Path(__file__).parent

# file -> (column, kind)  kind: 'price' -> log return; 'vol' -> log-diff
SERIES = {
    "xau_usd.csv": ("close", "price"),    # GC=F gold futures
    "dxy.csv": ("close", "price"),        # ICE dollar index
    "usd_thb.csv": ("close", "price"),    # USD->THB
    "k-fixed-a.csv": ("nav", "price"),    # KAsset global eq fund NAV
    "k-wpbalanced.csv": ("nav", "price"), # KAsset global balanced NAV
    "tdex-set50.csv": ("close", "price"), # ThaiDEX SET50 ETF
    "set.csv": ("close", "price"),        # SET broad index
    "set50.csv": ("close", "price"),      # SET50 index
    "set100.csv": ("close", "price"),     # SET100 index
    "sethd.csv": ("close", "price"),      # SET High Dividend
    "mai.csv": ("close", "price"),        # MAI small-cap index
}
VOL_FILE = ("set.csv", "volume")         # SET index share volume

LAGS = list(range(-10, 11))
GRANGER_MAXLAG = 5


def load_series(data_dir):
    """{name: pd.Series(date->value)} for every configured series."""
    out = {}
    for fname, (col, _kind) in SERIES.items():
        p = data_dir / fname
        if not p.exists():
            print(f"  skip {fname} (missing)")
            continue
        df = pd.read_csv(p, parse_dates=["date"])
        if col not in df.columns:
            print(f"  skip {fname} (no '{col}' column)")
            continue
        s = df.set_index("date")[col]
        s = pd.to_numeric(s.astype(str).str.replace(",", "", regex=False),
                          errors="coerce")
        out[fname.replace(".csv", "")] = s.dropna()
    # SET share volume -> log-diff series
    p = data_dir / VOL_FILE[0]
    if p.exists():
        df = pd.read_csv(p, parse_dates=["date"])
        v = pd.to_numeric(df.set_index("date")[VOL_FILE[1]], errors="coerce")
        v = v[v > 0]
        if len(v):
            out["set_vol"] = np.log(v).diff()
    return out


def returns_frame(series):
    """Align all series on common dates -> log-return panel."""
    prices = {k: np.log(v) for k, v in series.items() if k != "set_vol"}
    df = pd.DataFrame(prices).sort_index()
    rets = df.diff().dropna(how="all")
    if "set_vol" in series:
        rets["set_vol"] = series["set_vol"].reindex(rets.index)
    return rets


def pairwise_ccf(rets, lags=LAGS):
    """Cross-correlation of returns for every pair at all lags.

    corr(a_t, b_{t+lag}): positive lag => a leads b? We report
    corr(rets[a], rets[b].shift(lag)) so lag>0 means b's return at t+lag
    correlates with a at t -> a leads b.
    """
    cols = list(rets.columns)
    out = {}
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            pair = rets[[a, b]].dropna()
            if len(pair) < 120:
                continue
            ccf = {l: float(pair[a].corr(pair[b].shift(l)))
                   for l in lags}
            best_lag = max(ccf, key=lambda l: abs(ccf[l]))
            out[f"{a}~{b}"] = {
                "n": int(len(pair)),
                "best_lag": int(best_lag),
                "best_corr": round(ccf[best_lag], 4),
                "lag0": round(ccf[0], 4),
                "ccf": {str(k): round(v, 4) for k, v in ccf.items()},
            }
    return out


def granger_panel(rets, focus):
    """Bivariate Granger tests, both directions, focus vs every other."""
    res = {}
    others = [c for c in rets.columns if c != focus]
    for other in others:
        pair = rets[[focus, other]].dropna()
        if len(pair) < 10 * GRANGER_MAXLAG:
            continue
        entry = {}
        for cause, effect, tag in ((other, focus, f"{other}_causes_{focus}"),
                                   (focus, other, f"{focus}_causes_{other}")):
            test = pair[[effect, cause]]
            try:
                gc = grangercausalitytests(test, maxlag=GRANGER_MAXLAG)
                entry[tag] = {
                    str(l): round(float(gc[l][0]["ssr_ftest"][1]), 4)
                    for l in range(1, GRANGER_MAXLAG + 1)
                }
            except Exception as e:
                entry[tag] = {"error": str(e)}
        res[other] = entry
    return res


def var_panel(rets):
    """Truncated VAR on the common-overlap return panel."""
    df = rets.dropna()
    if len(df.columns) < 2 or len(df) < 60:
        return {"error": "insufficient overlap", "n": int(len(df))}
    try:
        model = VAR(df)
        fit = model.fit(maxlags=5, ic="aic")
        causality = {}
        for caused in df.columns:
            for causing in df.columns:
                if caused == causing:
                    continue
                try:
                    t = fit.test_causality(caused=caused, causing=causing,
                                           kind="f")
                    causality[f"{causing}_causes_{caused}"] = {
                        "f": round(float(t.test_statistic), 3),
                        "p": round(float(t.pvalue), 5),
                    }
                except Exception:
                    pass
        return {
            "n": int(len(df)),
            "k_ar": int(fit.k_ar),
            "variables": list(df.columns),
            "date_range": [str(df.index.min().date()),
                           str(df.index.max().date())],
            "granger_f_tests": causality,
        }
    except Exception as e:
        return {"error": str(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    args = ap.parse_args()
    data = Path(args.data_dir)

    series = load_series(data)
    print("series loaded:", {k: int(len(v)) for k, v in series.items()})
    rets = returns_frame(series)
    print(f"return panel: {len(rets)} rows "
          f"{rets.index.min().date()} -> {rets.index.max().date()}")
    print(rets.tail(3).round(5).to_string())

    ccf = pairwise_ccf(rets)
    # rank the strongest cross-correlations
    ranked = sorted(ccf.items(),
                    key=lambda kv: -abs(kv[1]["best_corr"]))[:15]
    print("\n=== strongest lagged return correlations ===")
    for pair, r in ranked:
        print(f"  {pair:35s} lag={r['best_lag']:+3d} "
              f"corr={r['best_corr']:+.3f} (lag0={r['lag0']:+.3f}, n={r['n']})")

    granger = {f: granger_panel(rets, f) for f in
               ("xau_usd", "usd_thb", "set", "set_vol")}
    print("\n=== Granger tests (p-values, lag 1-5) ===")
    for focus, res in granger.items():
        print(f"-- {focus} --")
        for other, entry in res.items():
            for tag, pv in entry.items():
                if "error" in pv:
                    continue
                best = min(pv.items(), key=lambda kv: kv[1])
                print(f"  {tag:40s} min p={best[1]} @lag{best[0]}")

    var = var_panel(rets)
    if "error" not in var:
        print(f"\n=== VAR k_ar={var['k_ar']} n={var['n']} "
              f"{var['date_range'][0]} -> {var['date_range'][1]} ===")
        sig = {k: v for k, v in var["granger_f_tests"].items()
               if v["p"] < 0.05}
        for k, v in sorted(sig.items(), key=lambda kv: kv[1]["p"])[:20]:
            print(f"  {k:40s} F={v['f']:.2f} p={v['p']}")
    else:
        print("VAR:", var)

    out = {
        "panel_rows": int(len(rets)),
        "date_range": [str(rets.index.min().date()),
                       str(rets.index.max().date())],
        "series_rows": {k: int(len(v)) for k, v in series.items()},
        "cross_correlation": ccf,
        "granger_bivariate": granger,
        "var": var,
    }
    dest = data / "thai_assets_results.json"
    dest.write_text(json.dumps(out, indent=2, default=str))
    print(f"\nsaved {dest}")


if __name__ == "__main__":
    main()
