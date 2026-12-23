#!/usr/bin/env python3
"""jh_bear_score.py — cold-grind bear-regime detector (BEN-2588
follow-up; the 2026 blind spot).

The jump-hazard family detects JUMP risk (vol regime + extension).
The 2026 bear (-30% Jun-Dec) ground lower in COLD regimes — no jumps,
just persistent trend decline; every jump score read calm while the
trail overlay rode fully exposed. This script builds PIT-ranked
bear-regime candidates mirroring score_ext's construction and asks:

  1. COVERAGE — does a bear score stay elevated through the 2026
     grind while jump scores sit cold?
  2. INFORMATION — forward 21d/63d returns conditioned on bear
     decile: does high bear predict poor fwd returns?
  3. RULE VALUE — bear_off (flat when bear>=0.9) vs buy&hold, and
     accumulate-veto: does conditioning COLD-regime accumulate on
     bear<0.5 improve the one positive advisor cell?

Candidates (all PIT trailing-5y ranks like score_ext, px = cumret
index):
  bear_dd    rank of drawdown-from-252d-high (deep dd -> hot)
  bear_trend rank of -ret_126d (strong downtrend -> hot)
  bear_sma   rank of 60d fraction of days below SMA200
  bear_comp  mean(bear_dd, bear_trend, bear_sma)

Outputs: data/jh_bear_score.json + docs/reports/jh-bear-score-<date>.md
Run on tony-dell lab dir: .venv/bin/python research/jh_bear_score.py
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jh_trade_eval import (LEGS, equity_stats, find_episodes,  # noqa: E402
                           load_leg)

DATA = Path(__file__).resolve().parent.parent / "data"
REPORTS = Path(__file__).resolve().parents[3] / "docs" / "reports"
RANK_W, RANK_MIN = 1260, 250
FWD = {"21d": 21, "63d": 63}


def bear_scores(df, ret_col):
    px = np.exp(df[ret_col].fillna(0.0).cumsum())
    dd = px / px.rolling(252).max() - 1.0
    bear_dd = (-dd).rolling(RANK_W, min_periods=RANK_MIN).rank(pct=True)
    bear_trend = (-(px.pct_change(126))).rolling(
        RANK_W, min_periods=RANK_MIN).rank(pct=True)
    sma = px.rolling(200).mean()
    below = (px < sma).astype(float)
    frac60 = below.rolling(60).mean()
    bear_sma = frac60.rolling(RANK_W, min_periods=RANK_MIN).rank(pct=True)
    comp = pd.concat([bear_dd, bear_trend, bear_sma], axis=1).mean(axis=1)
    return {"bear_dd": bear_dd, "bear_trend": bear_trend,
            "bear_sma": bear_sma, "bear_comp": comp}


def cond_table(df, score, ret, h=21):
    """Mean fwd h-day return by score decile."""
    fwd = ret.shift(-1)[::-1].rolling(h).sum()[::-1]
    d = pd.DataFrame({"s": score, "f": fwd}).dropna()
    d["dec"] = pd.qcut(d["s"], 10, labels=False, duplicates="drop")
    g = d.groupby("dec")["f"].agg(["mean", "count"])
    return {int(k): {"mean_fwd": round(float(v["mean"]), 4),
                     "n": int(v["count"])}
            for k, v in g.iterrows()}


def pos_off(df, ret_col, score, thr=0.9, reenter=0.7):
    """Flat when score>=thr; re-enter when score<reenter (hysteresis)."""
    n = len(df)
    out = np.ones(n)
    state = False
    s = score.values
    for i in range(n):
        v = s[i]
        if not np.isfinite(v):
            out[i] = 1.0
            continue
        if state:
            if v < reenter:
                state = False
        elif v >= thr:
            state = True
        out[i] = 0.0 if state else 1.0
    return pd.Series(out, index=df.index)


def eval_leg(csv_name, ret_col):
    df = load_leg(csv_name, ret_col)
    ret = df[ret_col]
    scores = bear_scores(df, ret_col)
    for k, v in scores.items():
        df[k] = v
    episodes = find_episodes(df, ret_col)
    bh = equity_stats(pd.Series(np.ones(len(df)), index=df.index),
                      ret)["logret"]
    out = {"csv": csv_name, "bh_logret": bh, "scores": {}}
    for name, sc in scores.items():
        rec = {"coverage_2026": {}, "cond_21d": cond_table(df, sc, ret, 21),
               "cond_63d": cond_table(df, sc, ret, 63)}
        # monthly mean score + fwd 21d ret through 2025-10..2026-12
        m = df[["date"]].copy()
        m["s"] = sc.values
        m["f21"] = ret.shift(-1)[::-1].rolling(21).sum()[::-1].values
        mm = m.set_index("date").resample("ME").agg(
            s=("s", "mean"), f=("f21", "mean"))
        rec["coverage_2026"] = {
            str(ix.date()): {"bear": round(float(r["s"]), 3),
                             "fwd21": (round(float(r["f"]), 4)
                                       if np.isfinite(r["f"]) else None)}
            for ix, r in mm.loc["2025-06":].iterrows()}
        # position rule
        for thr, re_ in ((0.9, 0.7), (0.8, 0.6)):
            pos = pos_off(df, ret_col, sc, thr, re_)
            st = equity_stats(pos, ret)
            rec[f"off_{thr}/{re_}"] = {
                "logret": st["logret"],
                "delta_vs_bh": round(st["logret"] - bh, 3),
                "maxdd": st["maxdd"], "exposure": st["exposure"]}
        out["scores"][name] = rec
    # accumulate-veto: COLD (ensx<0.5) AND bear<0.5 entries — quick
    # directional check on the one positive advisor cell is left to
    # the ledger; here just report bear score vs ensx correlation
    out["corr_bear_ensx"] = round(float(
        pd.concat([scores["bear_comp"], df["score_ensx_h5"]],
                  axis=1).corr().iloc[0, 1]), 3)
    return out


def render_md(res):
    L = [f"# Cold-grind bear-regime detector — {res['generated']}", "",
         "PIT 5y-ranked bear candidates vs buy&hold; the 2026 grind "
         "happened in cold jump regimes — does a trend score see it?",
         ""]
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — bh {r['bh_logret']:+.3f}, "
                 f"corr(bear_comp, ensx)={r['corr_bear_ensx']}")
        L.append("")
        L.append("| score | off@.9 Δbh | expo | off@.8 Δbh | "
                 "expo |")
        L.append("|---|---|---|---|---|")
        for name, rec in r["scores"].items():
            a, b = rec["off_0.9/0.7"], rec["off_0.8/0.6"]
            L.append(f"| {name} | {a['delta_vs_bh']:+.3f} "
                     f"| {a['exposure']} | {b['delta_vs_bh']:+.3f} "
                     f"| {b['exposure']} |")
        L.append("")
        # coverage table for best candidate
        best = r["scores"]["bear_comp"]["coverage_2026"]
        L.append("**bear_comp monthly (score / fwd21 ret):**")
        L.append("")
        L.append("| month | bear | fwd21 |")
        L.append("|---|---|---|")
        for mo, v in best.items():
            L.append(f"| {mo} | {v['bear']} | {v['fwd21']} |")
        L.append("")
        # decile table 21d for bear_comp
        dec = r["scores"]["bear_comp"]["cond_21d"]
        L.append("**bear_comp decile -> mean fwd21 ret:** " +
                 "; ".join(f"d{k}:{v['mean_fwd']:+.3f}"
                           for k, v in sorted(dec.items())))
        L.append("")
    L.append("_generated by research/jh_bear_score.py — synthetic "
             "score candidates on stored prices; no costs._")
    return "\n".join(L) + "\n"


def main():
    legs = {leg: eval_leg(c, r) for leg, (c, r) in LEGS.items()}
    res = {"generated": str(date.today()), "legs": legs}
    (DATA / "jh_bear_score.json").write_text(json.dumps(res, indent=2))
    md = render_md(res)
    md_out = REPORTS / f"jh-bear-score-{res['generated']}.md"
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(md)
    print(f"jh_bear_score -> {DATA/'jh_bear_score.json'}, {md_out}")


if __name__ == "__main__":
    main()
