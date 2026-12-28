#!/usr/bin/env python3
"""set_jump_direction_eval.py — validate directional jump-hazard scores.

Joins set_jump_risk_scores_{up,dn,abs2}.csv (phase-2, lag-1 PIT) to
forward 5d/10d stock returns and asks: do directional scores predict
direction, or only magnitude (abs2)?

Metrics per label and for the up-dn imbalance:
  - decile table: mean fwd ret, P(fwd<0), P(fwd<-2%), P(fwd>+2%)
  - Spearman IC vs fwd ret (pooled)
  - top-decile vs bottom-decile spread
  - imbalance: mean fwd when up-score>dn-score vs not; IC of (up-dn)
  - dn-score calibration: P(fwd5<0) by decile

Card: OPS-3560 (set-jump-direction-signals). Advisory only.

Usage:
  python3 research/set_jump_direction_eval.py --data <tier>/data \
      --out-json <tier>/data/set_jump_direction_eval.json \
      --out-md docs/reports/trading-strategy-eval/set-jump-direction-2026-12-28.md
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_jump_hazard as sjh  # noqa: E402  (reuses panel loaders)

FWD = {"fwd5": 5, "fwd10": 10}
LABELS = ("abs2", "up", "dn")


def load_scores(data, label):
    tag = "" if label == "abs2" else f"_{label}"
    p = data / f"set_jump_risk_scores{tag}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"])
    return df[["date", "symbol", "sector", "ret", "coverage",
               "score_h5"]].rename(columns={"score_h5": f"score_{label}"})


def build_close_panel(data, cal, names):
    closes = {}
    for f in sorted((data / "set_pit_stocks").glob("*.csv")):
        t = f.stem
        if t not in names:
            continue
        df = pd.read_csv(f, parse_dates=["date"], usecols=["date", "close"])
        df = (df.dropna(subset=["close"]).sort_values("date")
              .drop_duplicates("date").set_index("date"))
        closes[t] = df["close"].astype(float).reindex(cal)
    return pd.DataFrame(closes)


def decile_table(df, score_col, ret_col):
    d = df[[score_col, ret_col]].dropna()
    if len(d) < 500:
        return {"n": int(len(d))}
    d = d.copy()
    d["dec"] = pd.qcut(d[score_col].rank(method="first"), 10,
                       labels=False) + 1
    g = d.groupby("dec")[ret_col]
    tab = pd.DataFrame({
        "n": g.size(),
        "mean_bp": g.mean() * 1e4,
        "p_neg": g.apply(lambda s: (s < 0).mean()),
        "p_lt2": g.apply(lambda s: (s < -0.02).mean()),
        "p_gt2": g.apply(lambda s: (s > 0.02).mean()),
    })
    lo, hi = tab.loc[1], tab.loc[10]
    return {
        "n": int(len(d)),
        "deciles": {int(k): {kk: (round(float(vv), 4)
                                if isinstance(vv, float) else int(vv))
                             for kk, vv in v.items()}
                    for k, v in tab.iterrows()},
        "top_minus_bottom_bp": round(float(hi["mean_bp"] - lo["mean_bp"]), 1),
        "p_neg_d1": round(float(lo["p_neg"]), 4),
        "p_neg_d10": round(float(hi["p_neg"]), 4),
    }


def spearman_ic(df, score_col, ret_col):
    d = df[[score_col, ret_col]].dropna()
    if len(d) < 500:
        return None
    return round(float(d[score_col].corr(d[ret_col], method="spearman")), 5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-md", default=None)
    args = ap.parse_args()
    data = Path(args.data)

    scores = {l: load_scores(data, l) for l in LABELS}
    for l, s in scores.items():
        if s is None:
            print(f"missing scores for label {l}", file=sys.stderr)
            sys.exit(2)

    # panel: one row per (symbol, date) with lag-1 scores + fwd returns
    cal_src = sjh.load_index_close(data, "set.csv")
    cal = cal_src.index
    names = set()
    for s in scores.values():
        names |= set(s["symbol"].unique())
    names -= {"SET", "^SET"}
    C = build_close_panel(data, cal, names)

    # forward log returns per symbol (columns -> long frame)
    fwd = {}
    for hn, h in FWD.items():
        fwd[hn] = pd.DataFrame(
            {t: np.log(C[t].shift(-h) / C[t]) for t in C.columns}).stack(
            future_stack=True).rename("ret").reset_index()
        fwd[hn].columns = ["date", "symbol", hn]

    panel = None
    for label in LABELS:
        sc = scores[label].copy()
        sc = sc.sort_values(["symbol", "date"])
        # lag-1 PIT: score at t-1 close is knowable for day-t decisions
        sc["score_lag"] = sc.groupby("symbol")["score"].shift(1)
        part = sc[["date", "symbol", "score_lag"]].rename(
            columns={"score_lag": f"score_{label}_lag"})
        for hn in FWD:
            part = part.merge(fwd[hn], on=["date", "symbol"], how="left")
        panel = part if panel is None else panel.merge(
            part[["date", "symbol"] + [c for c in part.columns
                                       if c.startswith("score_")]],
            on=["date", "symbol"], how="outer")

    results = {"generated_at": str(pd.Timestamp.now()),
               "names": len(names), "rows": int(len(panel))}
    for label in LABELS:
        col = f"score_{label}_lag"
        results[label] = {hn: {
            "deciles": decile_table(panel, col, hn),
            "ic_spearman": spearman_ic(panel, col, hn),
        } for hn in FWD}

    panel["imb"] = panel["score_up_lag"] - panel["score_dn_lag"]
    for hn in FWD:
        d = panel[["imb", hn]].dropna()
        if len(d) >= 500:
            med = d["imb"].median()
            up_side = d[d["imb"] > med][hn]
            dn_side = d[d["imb"] <= med][hn]
            results.setdefault("imbalance", {})[hn] = {
                "n": int(len(d)),
                "ic_spearman": round(float(
                    d["imb"].corr(d[hn], method="spearman")), 5),
                "mean_fwd_upside_bp": round(float(up_side.mean() * 1e4), 1),
                "mean_fwd_dnside_bp": round(float(dn_side.mean() * 1e4), 1),
                "p_pos_upside": round(float((up_side > 0).mean()), 4),
                "p_pos_dnside": round(float((dn_side > 0).mean()), 4),
            }

    d = panel[["score_dn_lag", "fwd5"]].dropna()
    if len(d) >= 500:
        d = d.copy()
        d["dec"] = pd.qcut(d["score_dn_lag"].rank(method="first"), 10,
                           labels=False) + 1
        g = d.groupby("dec")["fwd5"].apply(lambda s: (s < 0).mean())
        results["dn_calibration_p_neg_by_decile"] = \
            {int(k): round(float(v), 4) for k, v in g.items()}

    out = json.dumps(results, indent=2, default=str)
    if args.out_json:
        Path(args.out_json).write_text(out)
    if args.out_md:
        Path(args.out_md).write_text(render_md(results))
    print(json.dumps({k: v for k, v in results.items()
                      if k in LABELS or k == "imbalance"}, indent=1)[:4000])


def render_md(res):
    L = ["# SET directional jump-hazard validation (OPS-3560)", ""]
    for label in LABELS:
        L.append(f"## label={label}")
        for hn, blk in res.get(label, {}).items():
            dt = blk.get("deciles", {})
            L.append(
                f"- {hn}: n={dt.get('n','?')} IC={blk.get('ic_spearman')} "
                f"top-bot={dt.get('top_minus_bottom_bp')}bp "
                f"p_neg d1/d10={dt.get('p_neg_d1')}/{dt.get('p_neg_d10')}")
        L.append("")
    imb = res.get("imbalance", {})
    if imb:
        L.append("## up-dn imbalance")
        for hn, b in imb.items():
            L.append(f"- {hn}: IC={b['ic_spearman']} "
                     f"up-side {b['mean_fwd_upside_bp']}bp vs "
                     f"dn-side {b['mean_fwd_dnside_bp']}bp "
                     f"(p_pos {b['p_pos_upside']}/{b['p_pos_dnside']})")
    cal = res.get("dn_calibration_p_neg_by_decile")
    if cal:
        L.append("\n## dn-score calibration: P(fwd5<0) by decile")
        L.append("  " + " ".join(f"d{k}={v}" for k, v in cal.items()))
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
