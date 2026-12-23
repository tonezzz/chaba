"""Standalone flow-signal eval (gold-flow-backtest card, part 2).

Question: do GLD tonnage flows or COT managed-money positioning predict
NEXT-WEEK gold returns unconditionally (no THB/trend overlay)?

Predictors (all point-in-time, availability-lagged like score_window.py):
  - tonnes_dt5 : 5-observation delta of GLD tonnes held (creations -
                 redemptions), from data/gld_flows.csv
  - tonnes_z5  : same delta z-scored vs trailing 252 obs
  - mm_pctile  : mm_net percentile vs trailing ~3y of COT reports
                 (usable +4d after report_date)

Target: fwd5 = close[t+5 rows] / close[t] - 1 on xau_usd.csv (GC=F
daily closes incl. Sunday sessions; ~5 sessions = one week).

Per predictor: quintile table (n, mean/median fwd ret, up-rate,
directional hit for the extreme quintiles), Spearman rank corr, and
the Q5-minus-Q1 spread with a t-stat. Writes data/flow_eval.json and
prints the tables.

Usage: .venv/bin/python flow_eval.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import score_window as sw

DATA = sw.DATA
OUT = DATA / "flow_eval.json"


def quintile_table(df, metric, target="fwd5"):
    """Quintile breakdown of `metric` vs forward returns."""
    d = df[[metric, target]].dropna()
    d = d[np.isfinite(d[metric]) & np.isfinite(d[target])]
    if len(d) < 100:
        return {"metric": metric, "n": int(len(d)), "note": "insufficient data"}
    d["q"] = pd.qcut(d[metric], 5, labels=False, duplicates="drop")
    rows = []
    for q in sorted(d["q"].unique()):
        sub = d[d["q"] == q]
        fwd = sub[target]
        rows.append({
            "quintile": int(q) + 1,
            "metric_range": [round(float(sub[metric].min()), 4),
                             round(float(sub[metric].max()), 4)],
            "n": int(len(sub)),
            "mean_fwd5_pct": round(float(fwd.mean() * 100), 4),
            "median_fwd5_pct": round(float(fwd.median() * 100), 4),
            "up_rate": round(float((fwd > 0).mean()), 4),
        })
    # directional hit on the extreme quintiles: Q5 = flow up -> expect up;
    # Q1 = flow down -> expect down.
    q1 = d[d["q"] == d["q"].min()][target]
    q5 = d[d["q"] == d["q"].max()][target]
    hit_q5 = float((q5 > 0).mean())
    hit_q1 = float((q1 < 0).mean())
    spread = float(q5.mean() - q1.mean())
    # t-stat for the Q5-Q1 mean difference (independent samples)
    t_stat, p_val = stats.ttest_ind(q5, q1, equal_var=False)
    spear = stats.spearmanr(d[metric], d[target])
    return {
        "metric": metric,
        "n": int(len(d)),
        "quintiles": rows,
        "extreme_quintile_hits": {"q5_up_hit_rate": round(hit_q5, 4),
                                  "q1_down_hit_rate": round(hit_q1, 4)},
        "q5_minus_q1_mean_fwd5_pct": round(spread * 100, 4),
        "q5_q1_ttest_t": round(float(t_stat), 3),
        "q5_q1_ttest_p": round(float(p_val), 4),
        "spearman_rho": round(float(spear.statistic), 4),
        "spearman_p": round(float(spear.pvalue), 4),
    }


def main():
    xau = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    xau = xau.sort_values("date").set_index("date")
    xau["fwd5"] = xau["close"].shift(-5) / xau["close"] - 1.0

    flow = sw.build_flow_frame()
    cot_pct = sw.load_cot_pctile()

    ev = pd.DataFrame(index=xau.index)
    if flow is not None:
        fl = flow.reindex(xau.index)
        ev["tonnes_dt5"] = fl["tonnes_dt5"]
        ev["tonnes_z5"] = fl["tonnes_z5"]
        ev["mm_dir"] = fl["mm_dir"]
    if cot_pct is not None:
        # pctile series indexed by avail date -> ffill onto xau dates
        ev["mm_pctile"] = cot_pct.reindex(xau.index, method="ffill")
    ev["fwd5"] = xau["fwd5"]
    ev = ev.dropna(subset=["fwd5"])

    results = {
        "generated": str(pd.Timestamp.now()),
        "price_source": "data/xau_usd.csv (post-OPS-2298 GC=F closes)",
        "fwd_window": "next 5 rows (~1 trading week)",
        "sample": {"from": str(ev.index.min().date()),
                   "to": str(ev.index.max().date()),
                   "n_days": int(len(ev))},
        "predictors": {},
    }
    for metric in ("tonnes_dt5", "tonnes_z5", "mm_pctile"):
        if metric in ev.columns:
            results["predictors"][metric] = quintile_table(ev, metric)

    # mm_dir is a {-1,0,+1} flag, not a magnitude -- directional means
    # instead of quintiles.
    if "mm_dir" in ev.columns:
        d = ev.dropna(subset=["mm_dir", "fwd5"])
        results["predictors"]["mm_dir"] = {
            "note": "direction flag: mean fwd5 by mm_net 4-report change sign",
            "by_direction": {
                str(int(k)): {
                    "n": int(len(g)),
                    "mean_fwd5_pct": round(float(g["fwd5"].mean() * 100), 4),
                    "up_rate": round(float((g["fwd5"] > 0).mean()), 4),
                }
                for k, g in d.groupby("mm_dir")
            },
        }

    # overlap read: does flow confirm or lead? corr of dt5 with SAME-day
    # and NEXT-day returns on the returns.csv universe is covered by the
    # variant table; here we add same-week spot check.
    OUT.write_text(json.dumps(results, indent=2))

    print(f"sample: {results['sample']}")
    for metric, res in results["predictors"].items():
        print(f"\n=== {metric} ===")
        if "quintiles" not in res:
            print(" ", res.get("note"))
            if "by_direction" in res:
                for k, v in res["by_direction"].items():
                    print(f"  dir={k}: n={v['n']} mean={v['mean_fwd5_pct']}% up={v['up_rate']}")
            continue
        print(f"  n={res['n']}  spearman={res['spearman_rho']} (p={res['spearman_p']})"
              f"  Q5-Q1={res['q5_minus_q1_mean_fwd5_pct']}% "
              f"(t={res['q5_q1_ttest_t']}, p={res['q5_q1_ttest_p']})")
        for q in res["quintiles"]:
            print(f"  Q{q['quintile']} [{q['metric_range'][0]:>8},{q['metric_range'][1]:>8}]"
                  f" n={q['n']:>4} mean={q['mean_fwd5_pct']:>7}% "
                  f"med={q['median_fwd5_pct']:>7}% up={q['up_rate']}")
        print(f"  extreme hits: {res['extreme_quintile_hits']}")
    print(f"\nSaved: {OUT}")


if __name__ == "__main__":
    main()
