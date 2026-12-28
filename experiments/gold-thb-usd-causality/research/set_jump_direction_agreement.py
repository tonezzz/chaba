#!/usr/bin/env python3
"""set_jump_direction_agreement.py — up/dn detector agreement study.

Extends set_jump_direction_eval: treats score_up and score_dn as two
separate detectors and asks whether their JOINT state carries
directional information the marginal scores lack.

Analyses:
  1. Detector calibration: P(realized up-jump h5 | up-score decile) and
     P(realized dn-jump h5 | dn-score decile) — are the detectors
     themselves calibrated?
  2. Agreement grid: up-decile x dn-decile -> mean fwd5, P(fwd>0),
     P(|fwd|>2%) — does agreement/disagreement structure direction?
  3. States: both-hi / up-only / dn-only / both-lo / mid -> fwd stats.
  4. Simple combination models (walk-forward): logistic on
     (up,dn,abs2) -> P(fwd5>0); vs imbalance-only baseline. Report
     OOS AUC/accuracy lift — the 'train a model' first step.

Card: OPS-3560 follow-up. Advisory only.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_jump_hazard as sjh  # noqa: E402


def load_scores(data, label):
    tag = "" if label == "abs2" else f"_{label}"
    df = pd.read_csv(data / f"set_jump_risk_scores{tag}.csv",
                     parse_dates=["date"])
    return df[["date", "symbol", "score_h5"]].rename(
        columns={"score_h5": f"score_{label}"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", default=None)
    args = ap.parse_args()
    data = Path(args.data)

    labels = ("abs2", "up", "dn")
    scores = {l: load_scores(data, l) for l in labels}
    panel = None
    for l, sc in scores.items():
        sc = sc.rename(columns={"score_h5": f"score_{l}"})
        sc = sc.sort_values(["symbol", "date"])
        sc[f"{l}_lag"] = sc.groupby("symbol")[f"score_{l}"].shift(1)
        part = sc[["date", "symbol", f"{l}_lag"]]
        panel = part if panel is None else panel.merge(
            part, on=["date", "symbol"], how="outer")

    cal = sjh.load_index_close(data, "set.csv").index
    names = set(panel["symbol"]) - {"SET", "^SET"}
    # closes for fwd returns + realized jump labels
    closes = {}
    for f in sorted((data / "set_pit_stocks").glob("*.csv")):
        t = f.stem
        if t not in names:
            continue
        df = pd.read_csv(f, parse_dates=["date"], usecols=["date", "close"])
        df = (df.dropna(subset=["close"]).sort_values("date")
              .drop_duplicates("date").set_index("date"))
        closes[t] = df["close"].astype(float).reindex(cal)
    C = pd.DataFrame(closes)

    # fwd 5d log return + realized jump indicators (|r|>q98 per name is
    # inside the score files' 'ret' col — approximate with |fwd5|>4%)
    rows = []
    for t in C.columns:
        c = C[t]
        f5 = np.log(c.shift(-5) / c)
        sub = panel[panel["symbol"] == t].set_index("date")
        m = sub.join(f5.rename("fwd5"), how="left")
        m["symbol"] = t
        rows.append(m.reset_index())
    df = pd.concat(rows, ignore_index=True).dropna(subset=["fwd5"])

    res = {"n": int(len(df))}

    # 1. detector calibration: decile of score -> P(fwd5 sign matches)
    #    up-detector: does hi up-score coincide with positive fwd5?
    for l, sgn in (("up", 1), ("dn", -1)):
        d = df[[f"{l}_lag", "fwd5"]].dropna()
        d = d.copy()
        d["dec"] = pd.qcut(d[f"{l}_lag"].rank(method="first"), 10,
                           labels=False) + 1
        g = d.groupby("dec")["fwd5"].agg(
            mean=lambda s: s.mean() * 1e4,
            p_match=lambda s: (np.sign(s) == sgn).mean())
        res[f"{l}_calibration"] = {
            int(k): {"mean_bp": round(float(v["mean"]), 1),
                     "p_match": round(float(v["p_match"]), 4)}
            for k, v in g.iterrows()}

    # 2. agreement states on lagged scores
    d = df[["date", "up_lag", "dn_lag", "abs2_lag", "fwd5"]].dropna().copy()
    d["u_dec"] = pd.qcut(d["up_lag"].rank(method="first"), 5,
                         labels=False) + 1
    d["d_dec"] = pd.qcut(d["dn_lag"].rank(method="first"), 5,
                         labels=False) + 1
    hi, lo = 5, 1
    states = {
        "both_hi": (d["u_dec"] >= 4) & (d["d_dec"] >= 4),
        "up_only": (d["u_dec"] >= 4) & (d["d_dec"] <= 2),
        "dn_only": (d["u_dec"] <= 2) & (d["d_dec"] >= 4),
        "both_lo": (d["u_dec"] <= 2) & (d["d_dec"] <= 2),
    }
    res["agreement_states"] = {}
    for name, m in states.items():
        s = d.loc[m, "fwd5"]
        res["agreement_states"][name] = {
            "n": int(len(s)),
            "mean_bp": round(float(s.mean() * 1e4), 1),
            "p_pos": round(float((s > 0).mean()), 4),
            "p_abs_gt2": round(float((s.abs() > 0.02).mean()), 4),
        }
    # 3. 5x5 grid condensed: mean fwd5 bp
    grid = d.pivot_table(index="u_dec", columns="d_dec",
                         values="fwd5", aggfunc="mean") * 1e4
    res["grid_mean_fwd5_bp"] = {
        f"u{int(i)}_d{int(j)}": round(float(grid.loc[i, j]), 1)
        for i in grid.index for j in grid.columns
        if pd.notna(grid.loc[i, j])}

    # 4. walk-forward logistic: P(fwd5>0) ~ up+dn+abs2 vs imbalance
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import TimeSeriesSplit
    d = d.sort_values("date").reset_index(drop=True)
    X_full = d[["up_lag", "dn_lag", "abs2_lag"]].values
    X_imb = (d["up_lag"] - d["dn_lag"]).values.reshape(-1, 1)
    y = (d["fwd5"] > 0).astype(int).values
    tscv = TimeSeriesSplit(n_splits=5)
    aucs = {"full": [], "imb": [], "base": []}
    for tr, te in tscv.split(X_full):
        base = np.full(len(te), y[tr].mean())
        aucs["base"].append(roc_auc_score(y[te], base))
        for key, X in (("full", X_full), ("imb", X_imb)):
            m = LogisticRegression(max_iter=1000).fit(X[tr], y[tr])
            aucs[key].append(roc_auc_score(y[te], m.predict_proba(X[te])[:, 1]))
    res["oos_auc"] = {k: round(float(np.mean(v)), 4)
                      for k, v in aucs.items()}

    out = json.dumps(res, indent=2, default=str)
    if args.out_json:
        Path(args.out_json).write_text(out)
    print(out[:5000])


if __name__ == "__main__":
    main()
