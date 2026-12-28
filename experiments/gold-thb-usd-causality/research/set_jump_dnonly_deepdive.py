#!/usr/bin/env python3
"""set_jump_dnonly_deepdive.py — is the dn_only bounce real?

Follow-up to set_jump_direction_agreement.py: the dn_only state
(hi dn-hazard, lo up-hazard quintiles) showed +75bp mean fwd5,
p_pos 54.5%, n=549. This digs whether it's robust or a small-sample
artifact before anyone trades it.

Tests:
  1. Horizon curve: fwd 1/3/5/10/20d mean + p_pos + left tail
  2. Stability: per-year means, per-name contribution (top-5 share),
     sub-periods (pre/post 2015)
  3. Conditioning: vs recent ret5/ret20 (is it just oversold?),
     abs2 level, sector, vi-proxy (none — flag)
  4. Threshold robustness: state defined at quintiles — sweep
     boundaries (hi>=3/4/5, lo<=1/2/3) and report mean fwd5 surface
  5. Baseline deltas: vs all-symbol-days, vs both_lo, vs random
     same-size samples (permutation p-value)
  6. Tail risk: p5/p10 of fwd5 within dn_only vs baseline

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

HORIZONS = {"fwd1": 1, "fwd3": 3, "fwd5": 5, "fwd10": 10, "fwd20": 20}


def load(data, label):
    tag = "" if label == "abs2" else f"_{label}"
    df = pd.read_csv(data / f"set_jump_risk_scores{tag}.csv",
                     parse_dates=["date"])
    return df[["date", "symbol", "sector", "ret", "score_h5"]].rename(
        columns={"score_h5": f"score_{label}"})


def stats(s):
    s = pd.Series(s).dropna()
    if len(s) < 30:
        return {"n": int(len(s))}
    return {
        "n": int(len(s)),
        "mean_bp": round(float(s.mean() * 1e4), 1),
        "median_bp": round(float(s.median() * 1e4), 1),
        "p_pos": round(float((s > 0).mean()), 4),
        "p10_bp": round(float(s.quantile(0.10) * 1e4), 1),
        "p90_bp": round(float(s.quantile(0.90) * 1e4), 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", default=None)
    args = ap.parse_args()
    data = Path(args.data)

    scores = {l: load(data, l) for l in ("abs2", "up", "dn")}
    panel = None
    for l, sc in scores.items():
        sc = sc.sort_values(["symbol", "date"])
        sc[f"{l}_lag"] = sc.groupby("symbol")[f"score_{l}"].shift(1)
        part = sc[["date", "symbol", "sector", "ret",
                   f"{l}_lag"]]
        panel = part if panel is None else panel.merge(
            part, on=["date", "symbol", "sector", "ret"], how="outer")

    cal = sjh.load_index_close(data, "set.csv").index
    names = set(panel["symbol"]) - {"SET", "^SET"}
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

    rows = []
    for t in C.columns:
        c = C[t]
        sub = panel[panel["symbol"] == t].set_index("date")
        m = pd.DataFrame(index=sub.index)
        for hn, h in HORIZONS.items():
            m[hn] = np.log(c.shift(-h) / c)
        m["ret5"] = np.log(c / c.shift(5))
        m["ret20"] = np.log(c / c.shift(20))
        for col in sub.columns:
            m[col] = sub[col]
        m["symbol"] = t
        rows.append(m.reset_index())
    df = pd.concat(rows, ignore_index=True)
    df = df.rename(columns={"index": "date", "level_0": "date"})
    if "date" not in df.columns:
        df = df.rename(columns={df.columns[0]: "date"})

    res = {"n_total": int(len(df))}

    # quintile states (same as agreement study)
    d = df.dropna(subset=["up_lag", "dn_lag"]).copy()
    d["u_q"] = d.groupby("symbol")["up_lag"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 5, labels=False))
    d["d_q"] = d.groupby("symbol")["dn_lag"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 5, labels=False))

    # NOTE: agreement study used pooled quintiles; per-symbol quintiles
    # are stricter PIT. Report both boundary conventions.
    d["dn_only_pooled"] = ((d["dn_lag"] >= d["dn_lag"].quantile(0.8)) &
                           (d["up_lag"] <= d["up_lag"].quantile(0.4)))
    d["dn_only_sym"] = ((d["d_q"] == 4) & (d["u_q"] <= 1))

    for tag, mask in (("pooled_q80/q40", "dn_only_pooled"),
                      ("per_symbol_q5", "dn_only_sym")):
        sub = d[d[mask]]
        base = d[~d[mask]]
        res[tag] = {"n": int(len(sub))}
        for hn in HORIZONS:
            res[tag][hn] = stats(sub[hn])
            res[tag][hn + "_base_mean_bp"] = round(
                float(base[hn].mean() * 1e4), 1) if len(base) else None
        # stability
        res[tag]["per_year"] = {
            str(y): (stats(g["fwd5"]).get("mean_bp"))
            for y, g in sub.groupby(sub["date"].dt.year)
            if len(g) >= 10}
        res[tag]["top5_names_share"] = round(float(
            sub.groupby("symbol")["fwd5"].sum().sort_values(
                ascending=False).head(5).sum() /
            sub["fwd5"].sum()), 3) if sub["fwd5"].sum() != 0 else None
        res[tag]["per_name_n"] = sub["symbol"].value_counts().head(8).to_dict()
        # conditioning on recent return
        for cond_name, cond in (
                ("ret5_lt-3%", sub["ret5"] < -0.03),
                ("ret5_gt+3%", sub["ret5"] > 0.03),
                ("ret5_flat", sub["ret5"].abs() <= 0.03)):
            res[tag]["cond_" + cond_name] = stats(sub.loc[cond, "fwd5"])
        # sector split
        res[tag]["by_sector"] = {
            s: stats(g["fwd5"])
            for s, g in sub.groupby("sector") if len(g) >= 15}

    # threshold surface: hi-threshold x lo-threshold on pooled scores
    surface = {}
    for hi_q in (0.6, 0.7, 0.8, 0.9):
        for lo_q in (0.1, 0.2, 0.3, 0.4):
            m = ((d["dn_lag"] >= d["dn_lag"].quantile(hi_q)) &
                 (d["up_lag"] <= d["up_lag"].quantile(lo_q)))
            s = d.loc[m, "fwd5"]
            surface[f"dn>={hi_q}_up<={lo_q}"] = {
                "n": int(len(s)),
                "mean_bp": round(float(s.mean() * 1e4), 1) if len(s) else None,
                "p_pos": round(float((s > 0).mean()), 4) if len(s) else None}
    res["threshold_surface"] = surface

    # permutation test: dn_only_pooled vs random same-n samples
    rng = np.random.default_rng(0)
    vals = d["fwd5"].values
    n_dn = int(d["dn_only_pooled"].sum())
    obs = d.loc[d["dn_only_pooled"], "fwd5"].mean()
    cnt = 0
    for _ in range(2000):
        if rng.choice(vals, size=n_dn, replace=False).mean() >= obs:
            cnt += 1
    res["perm_p_value"] = round(cnt / 2000, 4)

    out = json.dumps(res, indent=2, default=str)
    if args.out_json:
        Path(args.out_json).write_text(out)
    print(json.dumps({k: v for k, v in res.items()
                      if not k.startswith(("per_year", "by_sector"))},
                     indent=1)[:6000])


if __name__ == "__main__":
    main()
