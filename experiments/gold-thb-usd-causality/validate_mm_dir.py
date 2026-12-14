"""Honest validation of the mm_dir (COT managed-money net-direction)
next-week gold signal — card gold-cot-mm-dir-signal.

The flow_eval.py run flagged mm_dir (sign of mm_net change over the last
COT_DIR_WEEKS reports) as the one "real" signal: mean next-5-session XAU
return +0.167% when specs are cutting vs +0.038% when adding
(t=-2.33, p=0.020, n~5448 days 2011-2026). This script stress-tests it:

  (a) multiple-testing: enumerate every hypothesis test actually run by
      flow_eval.py and score_window.py, apply Bonferroni and
      Benjamini-Hochberg (HFDR) across the full family.
  (b) subperiod stability: same contrast in 2011-2016 / 2017-2021 /
      2022-2026, plus a per-COT-report (non-overlapping) variant.
  (c) interaction: does mm_dir survive conditioning on the cotgate
      pctile extreme and on pctile terciles, or is it redundant?
  (d) capacity: daily mark-to-market sim of tradable position rules,
      net of turnover cost at several bps assumptions.

Writes data/mm_dir_validation.json and prints the tables.

Usage: .venv/bin/python validate_mm_dir.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import score_window as sw

DATA = sw.DATA
OUT = DATA / "mm_dir_validation.json"

COST_BPS = [0.5, 2.0, 5.0]  # per unit of notional turned over


def welch(a, b):
    """Welch t-test of mean(a)-mean(b); returns dict."""
    a = pd.Series(a).dropna()
    b = pd.Series(b).dropna()
    if len(a) < 5 or len(b) < 5:
        return {"n_a": int(len(a)), "n_b": int(len(b)), "note": "insufficient"}
    t, p = stats.ttest_ind(a, b, equal_var=False)
    return {
        "n_a": int(len(a)), "n_b": int(len(b)),
        "mean_a_pct": round(float(a.mean() * 100), 4),
        "mean_b_pct": round(float(b.mean() * 100), 4),
        "spread_pct": round(float((a.mean() - b.mean()) * 100), 4),
        "t": round(float(t), 3), "p": round(float(p), 5),
    }


def build_eval_frame():
    """Daily event frame: mm_dir, mm_pctile, tonnes_z5, fwd5, xau daily ret."""
    xau = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    xau = xau.sort_values("date").set_index("date")
    xau["fwd5"] = xau["close"].shift(-5) / xau["close"] - 1.0
    xau["dret"] = xau["close"].pct_change()

    flow = sw.build_flow_frame()
    cot_pct = sw.load_cot_pctile()
    ev = pd.DataFrame(index=xau.index)
    if flow is not None:
        fl = flow.reindex(xau.index)
        ev["mm_dir"] = fl["mm_dir"]
        ev["tonnes_z5"] = fl["tonnes_z5"]
    if cot_pct is not None:
        ev["mm_pctile"] = cot_pct.reindex(xau.index, method="ffill")
    ev["fwd5"] = xau["fwd5"]
    ev["dret"] = xau["dret"]
    ev["close"] = xau["close"]
    return ev.dropna(subset=["fwd5"])


def dir_contrast(d):
    """cut (mm_dir=-1) vs add (mm_dir=+1) mean fwd5."""
    cut = d.loc[d["mm_dir"] == -1, "fwd5"]
    add = d.loc[d["mm_dir"] == 1, "fwd5"]
    return welch(cut, add)


def per_report_test():
    """Non-overlapping variant: one obs per COT report (avail date),
    fwd5 measured from that day's close. Removes the ~4-day ffill
    duplication and most of the 5-day window overlap."""
    cot = pd.read_csv(DATA / "cot_gc.csv", parse_dates=["report_date"])
    cot = cot.sort_values("report_date").reset_index(drop=True)
    cot["mm_net"] = (pd.to_numeric(cot["mm_long"], errors="coerce")
                     - pd.to_numeric(cot["mm_short"], errors="coerce"))
    cot["mm_dir"] = np.sign(cot["mm_net"] - cot["mm_net"].shift(sw.COT_DIR_WEEKS))
    cot["avail"] = cot["report_date"] + pd.Timedelta(days=4)
    xau = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    xau = xau.sort_values("date").set_index("date")
    px = xau["close"].reindex(cot["avail"].dt.normalize().unique())
    # nearest trading day at/after avail
    closes = xau["close"]
    rows = []
    for _, r in cot.dropna(subset=["mm_dir"]).iterrows():
        if r["mm_dir"] == 0:
            continue
        d = r["avail"].normalize()
        idx = closes.index.searchsorted(d, side="left")
        if idx + 5 >= len(closes):
            continue
        fwd = closes.iloc[idx + 5] / closes.iloc[idx] - 1.0
        rows.append({"avail": d, "mm_dir": int(r["mm_dir"]), "fwd5": fwd})
    rep = pd.DataFrame(rows)
    return rep, welch(rep.loc[rep.mm_dir == -1, "fwd5"],
                      rep.loc[rep.mm_dir == 1, "fwd5"])


def interaction_checks(ev):
    """Does mm_dir add anything beyond the cotgate pctile extreme?"""
    d = ev.dropna(subset=["mm_dir", "mm_pctile", "fwd5"]).copy()
    d = d[d["mm_dir"] != 0]
    d["cotgate_extreme"] = (d["mm_pctile"] > 0.9) | (d["mm_pctile"] < 0.1)
    d["pctile_tercile"] = pd.qcut(d["mm_pctile"], 3, labels=["low", "mid", "high"])

    # 2x2: cotgate state x mm_dir sign
    grid = {}
    for ext in (False, True):
        for sgn in (-1, 1):
            sub = d[(d["cotgate_extreme"] == ext) & (d["mm_dir"] == sgn)]
            grid[f"extreme={ext},dir={sgn}"] = {
                "n": int(len(sub)),
                "mean_fwd5_pct": round(float(sub["fwd5"].mean() * 100), 4),
                "up_rate": round(float((sub["fwd5"] > 0).mean()), 4),
            }
    # mm_dir contrast within each cotgate state
    within = {}
    for ext in (False, True):
        sub = d[d["cotgate_extreme"] == ext]
        within[f"cotgate_extreme={ext}"] = dir_contrast(sub)
    # and within pctile terciles (level-controlled)
    by_tercile = {str(k): dir_contrast(g) for k, g in d.groupby("pctile_tercile", observed=True)}
    # redundancy: corr(mm_dir, pctile); pctile distribution by dir
    corr = stats.spearmanr(d["mm_dir"], d["mm_pctile"])
    pct_by_dir = {
        str(int(k)): {
            "mean_pctile": round(float(g["mm_pctile"].mean()), 4),
            "share_extreme": round(float(g["cotgate_extreme"].mean()), 4),
        }
        for k, g in d.groupby("mm_dir")
    }
    return {
        "grid_2x2": grid,
        "dir_contrast_within_cotgate_state": within,
        "dir_contrast_within_pctile_tercile": by_tercile,
        "spearman_mm_dir_vs_pctile": {"rho": round(float(corr.statistic), 4),
                                       "p": round(float(corr.pvalue), 5)},
        "pctile_by_dir": pct_by_dir,
        "n": int(len(d)),
    }


def capacity_sim(ev):
    """Daily mark-to-market of position rules driven by mm_dir.

    pos_t (set at day-t close from info known at t) earns day t+1's
    return. Turnover cost charged on position changes. Strategies:
      cutlong : +1 when mm_dir==-1 else 0
      spread  : +1 when -1, -1 when +1, 0 when 0
      always  : +1 every day (drift baseline)
    """
    d = ev.dropna(subset=["dret"]).copy()
    d["pos_cutlong"] = (d["mm_dir"] == -1).astype(float)
    d["pos_spread"] = d["mm_dir"].map({-1.0: 1.0, 1.0: -1.0, 0.0: 0.0}).fillna(0.0)
    d["pos_always"] = 1.0
    # signal known at close t -> position effective for return t+1
    out = {}
    days_per_year = 252
    for col in ("pos_cutlong", "pos_spread", "pos_always"):
        pos = d[col].shift(1).fillna(0.0)
        gross = (pos * d["dret"]).dropna()
        turnover = pos.diff().abs().fillna(0.0)
        ann_gross = float(gross.mean() * days_per_year)
        # weekly turnover stats
        wk_to = turnover.groupby(d.index.to_period("W")).sum()
        rec = {
            "n_days": int(len(gross)),
            "ann_gross_return_pct": round(ann_gross * 100, 2),
            "ann_vol_pct": round(float(gross.std() * np.sqrt(days_per_year) * 100), 2),
            "sharpe_gross": round(float(gross.mean() / gross.std() * np.sqrt(days_per_year)), 3)
            if gross.std() > 0 else None,
            "mean_weekly_turnover": round(float(wk_to.mean()), 3),
            "max_drawdown_pct": round(float(
                (gross.cumsum() - gross.cumsum().cummax()).min() * 100), 2),
        }
        for bps in COST_BPS:
            net = gross - turnover * (bps / 1e4)
            rec[f"ann_net_{bps}bps_pct"] = round(float(net.mean() * days_per_year * 100), 2)
            rec[f"sharpe_net_{bps}bps"] = round(
                float(net.mean() / net.std() * np.sqrt(days_per_year)), 3) if net.std() > 0 else None
        out[col] = rec
    return out


def test_inventory(ev, rep, rep_welch):
    """(a) Count every hypothesis test run across flow_eval.py +
    score_window.py, gather their p-values, apply corrections."""
    pvals = {}  # name -> p

    # --- flow_eval.py: quintile_table runs spearman + Q5-Q1 ttest per
    # metric on (tonnes_dt5, tonnes_z5, mm_pctile); mm_dir got a
    # directional-mean table with NO test in code — the p=0.020 in the
    # report came from a Welch t on the two direction groups.
    # Rebuild the flow_eval frame identically (same loaders).
    evq = ev.dropna(subset=["fwd5"])
    fe = pd.DataFrame(index=ev.index)
    flow = sw.build_flow_frame()
    fl = flow.reindex(ev.index)
    fe["tonnes_dt5"] = fl["tonnes_dt5"]
    fe["tonnes_z5"] = fl["tonnes_z5"]
    fe["mm_dir"] = fl["mm_dir"]
    fe["mm_pctile"] = ev["mm_pctile"]
    fe["fwd5"] = ev["fwd5"]
    fe = fe.dropna(subset=["fwd5"])
    for metric in ("tonnes_dt5", "tonnes_z5", "mm_pctile"):
        d = fe[[metric, "fwd5"]].dropna()
        d = d[np.isfinite(d[metric]) & np.isfinite(d["fwd5"])]
        if len(d) < 100:
            continue
        d["q"] = pd.qcut(d[metric], 5, labels=False, duplicates="drop")
        q1 = d[d["q"] == d["q"].min()]["fwd5"]
        q5 = d[d["q"] == d["q"].max()]["fwd5"]
        _, p_t = stats.ttest_ind(q5, q1, equal_var=False)
        spear = stats.spearmanr(d[metric], d["fwd5"])
        pvals[f"flow_eval:{metric}:q5q1_t"] = float(p_t)
        pvals[f"flow_eval:{metric}:spearman"] = float(spear.pvalue)
    # mm_dir Welch (the headline test) + Mann-Whitney robustness +
    # per-report variant — count each as a test actually computed here.
    dd = fe.dropna(subset=["mm_dir", "fwd5"])
    cut = dd.loc[dd.mm_dir == -1, "fwd5"]
    add = dd.loc[dd.mm_dir == 1, "fwd5"]
    _, p_mm = stats.ttest_ind(cut, add, equal_var=False)
    pvals["mm_dir:welch_daily"] = float(p_mm)
    _, p_mw = stats.mannwhitneyu(cut, add, alternative="two-sided")
    pvals["mm_dir:mannwhitney_daily"] = float(p_mw)
    pvals["mm_dir:welch_per_report"] = float(rep_welch["p"])

    # --- score_window.py: per variant, score() emits
    # p_value_vs_50pct and p_value_vs_naive_baseline (binomial tests).
    # Walk the json generically: variant blocks live at top level and
    # nested under flow_variants / sentiment.
    sw_json = json.loads((DATA / "scored_window.json").read_text())
    n_sw = 0

    def walk(node, path=""):
        nonlocal n_sw
        if isinstance(node, dict):
            w = node.get("window")
            if isinstance(w, dict) and "p_value_vs_50pct" in w:
                for pk in ("p_value_vs_50pct", "p_value_vs_naive_baseline"):
                    if w.get(pk) is not None:
                        name = f"score_window:{node.get('variant', path)}:{pk}"
                        pvals[name] = float(w[pk])
                        n_sw += 1
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(sw_json)

    # corrections
    names = sorted(pvals)
    pv = np.array([pvals[n] for n in names])
    m = len(pv)
    bonf = np.minimum(pv * m, 1.0)
    # Benjamini-Hochberg
    order = np.argsort(pv)
    ranked = pv[order]
    bh = np.empty(m)
    prev = 1.0
    for i in range(m - 1, -1, -1):
        val = ranked[i] * m / (i + 1)
        prev = min(prev, val)
        bh[order[i]] = min(prev, 1.0)
    table = [{
        "test": n,
        "p": round(float(pvals[n]), 5),
        "bonferroni_p": round(float(b * m), 5),
        "bh_q": round(float(bh[i]), 5),
    } for i, (n, b) in enumerate(zip(names, bonf))]
    table.sort(key=lambda r: r["p"])
    return {
        "n_tests_total": m,
        "n_tests_score_window_binomial": n_sw,
        "bonferroni_alpha": round(0.05 / m, 5),
        "table": table,
        "mm_dir_results": {
            "welch_daily": {"p": round(float(pvals["mm_dir:welch_daily"]), 5),
                            "bonferroni_p": round(float(pvals["mm_dir:welch_daily"] * m), 5),
                            "bh_q": round(float(bh[names.index("mm_dir:welch_daily")]), 5)},
            "per_report": rep_summary(rep),
        },
    }


def rep_summary(rep):
    return {"n_reports": int(len(rep)),
            "by_dir": {str(int(k)): {"n": int(len(g)),
                                     "mean_fwd5_pct": round(float(g["fwd5"].mean() * 100), 4)}
                       for k, g in rep.groupby("mm_dir")}}


def main():
    ev = build_eval_frame()
    rep, rep_welch = per_report_test()

    # (b) subperiods on the daily frame
    sub = {}
    for label, lo, hi in (("2011-2016", "2011-01-01", "2016-12-31"),
                          ("2017-2021", "2017-01-01", "2021-12-31"),
                          ("2022-2026", "2022-01-01", "2026-12-31")):
        d = ev.loc[lo:hi]
        sub[label] = dir_contrast(d)
        sub[label]["n_days"] = int(len(d))

    results = {
 "generated": str(pd.Timestamp.now()),
        "sample": {"from": str(ev.index.min().date()),
                   "to": str(ev.index.max().date()),
                   "n_days": int(len(ev))},
        "headline_daily": dir_contrast(ev),
        "per_report_nonoverlap": {**rep_welch, **rep_summary(rep)},
        "subperiods": sub,
        "multiple_testing": test_inventory(ev, rep, rep_welch),
        "interaction": interaction_checks(ev),
        "capacity": capacity_sim(ev),
    }
    OUT.write_text(json.dumps(results, indent=2, default=str))

    mt = results["multiple_testing"]
    print(f"tests run: {mt['n_tests_total']}  bonferroni alpha={mt['bonferroni_alpha']}")
    for r in mt["table"][:12]:
        print(f"  p={r['p']:<8} bonf={r['bonferroni_p']:<8} bh_q={r['bh_q']:<8} {r['test']}")
    print("\nheadline:", results["headline_daily"])
    print("per-report:", results["per_report_nonoverlap"])
    print("\nsubperiods:")
    for k, v in sub.items():
        print(f"  {k}: {v}")
    print("\ninteraction grid:", json.dumps(results["interaction"]["grid_2x2"], indent=1))
    print("within cotgate:", results["interaction"]["dir_contrast_within_cotgate_state"])
    print("within tercile:", results["interaction"]["dir_contrast_within_pctile_tercile"])
    print("\ncapacity:", json.dumps(results["capacity"], indent=1))
    print(f"\nSaved: {OUT}")


if __name__ == "__main__":
    main()
