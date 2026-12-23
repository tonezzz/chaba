#!/usr/bin/env python3
"""Recommendation backtests on production OOS score columns (OPS-2437).

BT1 ensemble value: score_h/evt/emp/ens/ens3 top-decile lift on the
    production label (abs2 h5 ~ tail tier), both legs, era splits.
BT2 streak trigger: event rate by streak bucket vs score decile —
    does persistence add lift beyond level?
BT3 term structure: do mid-tier emp scores (t010/t015) predict the
    production tail label? slope signal?
"""
import sys
import numpy as np
import pandas as pd

DATA = "/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"
ERAS = [("e_91_05", "1991-01-01", "2005-12-31"),
        ("e_06_15", "2006-01-01", "2015-12-31"),
        ("e_16p", "2016-01-01", "2099-12-31")]


def label_abs2_h5(df, ret_col):
    r = df[ret_col]
    # abs2 label ~ |fwd 5d move| > q98(|ret|) — approximate with fixed
    # 2.5% for cross-leg comparability AND the adaptive version
    fwd = r.abs().shift(-1)[::-1].rolling(5).max()[::-1]
    thr_q = r.abs().quantile(0.98)
    return (fwd > thr_q).astype(float), thr_q, (fwd > 0.025).astype(float)


def lift(d, ycol="y"):
    d = d.dropna(subset=[ycol])
    if len(d) < 200:
        return None
    base = d[ycol].mean()
    if base <= 0:
        return None
    k = max(3, len(d) // 10)
    top = d.nlargest(k, "s")
    return {"n": len(d), "base": round(base, 4),
            "top_rate": round(top[ycol].mean(), 4),
            "lift": round(top[ycol].mean() / base, 2)}


def era_lifts(df, scols, y):
    out = {}
    for sc in scols:
        row = {}
        for en, lo, hi in ERAS:
            m = ((df.index >= lo) & (df.index <= hi))
            d = pd.DataFrame({"s": df[sc], "y": y})
            d = d[np.asarray(m, dtype=bool)]
            r = lift(d)
            row[en] = r["lift"] if r else None
        out[sc] = row
    return out


for leg, tag, retcol in [("", "USD", "xau_ret"),
                         ("thb_", "THB", "xaut_ret")]:
    hz = pd.read_csv(f"{DATA}/jump_hazard_{leg}abs2.csv",
                     parse_dates=["date"]).set_index("date")
    # returns: hazard csv carries xau_ret; thb leg adds xaut_ret col
    ret = hz[retcol] if retcol in hz.columns else hz["xau_ret"]
    yq, thr_q, yf = label_abs2_h5(hz.assign(**{retcol: ret}), retcol)
    print(f"\n{'='*72}\n{tag} leg — abs2 label (adaptive q98 thr={thr_q:.4f}; "
          f"fixed-2.5% variant also computed)\n{'='*72}")

    # ---------------- BT1: ensemble value ----------------
    scols = [c for c in ["score_h5", "score_evt_h5", "score_emp_h5",
                         "score_ens_h5", "score_ens3_h5"]
             if c in hz.columns]
    df1 = hz.copy()
    df1["y"] = yq.values
    print("\nBT1 — top-decile lift on abs2-q98 h5 label:")
    for sc in scols:
        r = lift(pd.DataFrame({"s": df1[sc], "y": df1["y"]}))
        print(f"  {sc:18s} lift={r['lift'] if r else '-'} "
              f"base={r['base'] if r else '-'}")
    print("  era splits:")
    for sc, row in era_lifts(df1, scols, yq.values).items():
        print(f"    {sc:18s} {row['e_91_05']}/{row['e_06_15']}/{row['e_16p']}")

    # ---------------- BT2: streak trigger ----------------
    print("\nBT2 — streak buckets vs event rate (abs2 h5):")
    for fam in ["streak_emp_h5", "streak_evt_h5", "streak_h5"]:
        if fam not in hz.columns:
            continue
        st = hz[fam].fillna(0)
        buckets = {"0": st == 0,
                   "1-4": (st >= 1) & (st <= 4),
                   "5-9": (st >= 5) & (st <= 9),
                   "10+": st >= 10}
        print(f"  {fam}:")
        for bn, m in buckets.items():
            d = pd.DataFrame({"y": yq})[m.values]
            if len(d) > 50:
                print(f"    streak {bn:4s}: n={len(d):5d} "
                      f"event_rate={d.y.mean():.3f} "
                      f"(base {yq.mean():.3f})")
    # combined: score>=0.9 with/without streak>=5
    for fam, sc in [("emp", "score_emp_h5"), ("evt", "score_evt_h5")]:
        s = hz[sc]; st = hz.get(f"streak_{fam}_h5", pd.Series(0, index=hz.index))
        hi = s >= 0.9
        for cond_name, m in [("score>=.9", hi),
                             ("+.streak>=5", hi & (st >= 5)),
                             ("+.streak>=10", hi & (st >= 10))]:
            d = pd.DataFrame({"y": yq})[m.values]
            if len(d) > 30:
                print(f"  {fam} {cond_name:14s}: n={len(d):5d} "
                      f"rate={d.y.mean():.3f}")

    # ---------------- BT3: term structure ----------------
    print("\nBT3 — mid-tier emp scores vs tail label:")
    tscols = [c for c in ["score_emp_t010_h5", "score_emp_t015_h5"]
              if c in hz.columns]
    if tscols:
        # slope: t015 - t010 (term-structure curvature)
        hz["tier_slope"] = hz["score_emp_t015_h5"] - hz["score_emp_t010_h5"]
        allsc = tscols + ["score_emp_h5", "tier_slope"]
        for sc in allsc:
            r = lift(pd.DataFrame({"s": hz[sc], "y": yq.values}))
            if r:
                print(f"  {sc:20s} lift_on_tail={r['lift']} "
                      f"(base {r['base']})")
        # does mid-tier predict tail better than tail predicts tail?
        for sc in tscols:
            row = era_lifts(hz.assign(y=yq.values), [sc], yq.values)[sc]
            print(f"    era {sc}: {row}")
