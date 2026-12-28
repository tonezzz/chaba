#!/usr/bin/env python3
"""set_direction_features.py — hunt for direction signals in price/volume.

After OPS-3560 proved the jump-hazard features are magnitude-only and
OPS-3580 found investor-flow data too sparse for per-stock backtests,
this evaluates classic directional price/volume features that the hazard
model does NOT use, against forward returns on the full set_pit_stocks
panel.

Features (all computable historically, lag-1 PIT — feature at day t uses
info through t's close and predicts fwd returns starting t+1):
  vol_z       volume / rolling-252d median volume      (volume surprise)
  vol_trend   mean(vol,5) / mean(vol,60)
  turn_z      close*volume / rolling-252d median $vol  (liquidity surprise)
  rv20        20d realized vol / trailing-252d median  (vol regime)
  dd52        close / 252d max close - 1               (drawdown depth)
  mom5/20/60  cumulative log return                    (momentum/reversal)
  gap         open / prev_close - 1                    (overnight gap)
  pos_range   (close-low)/(high-low)                   (intraday strength)
  amihud      |ret| / dollar_vol (log)                 (illiquidity premium)
  jump_abs2/up/dn  lagged hazard scores when present   (context check)

Targets: fwd1/fwd5/fwd10 log returns.
Metrics per feature x target: pooled Spearman IC, decile spread
(d9 mean - d1 mean), and P(top-decile fwd>0) - P(bot-decile fwd>0).

Card: OPS-3580 (set-investor-flow-direction-dig, pivoted — flow data
sparse; this is the direction hunt with data we actually have).
Advisory only.

Usage:
  python3 research/set_direction_features.py --data <tier>/data \
      --out-json <tier>/data/set_direction_features.json \
      --out-md docs/reports/trading-strategy-eval/set-direction-features-2026-12-28.md
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_jump_hazard as sjh  # noqa: E402  (calendar, split-screen, live mask)

FWDS = {"fwd1": 1, "fwd5": 5, "fwd10": 10}
MIN_OBS = 300          # per-symbol minimum history
MIN_NAME_DAYS = 2000   # pooled sample floor per metric cell (warn only)


def build_symbol_panel(f, cal):
    """One symbol -> DataFrame indexed on cal with OHLCV + derived feats."""
    df = pd.read_csv(f, parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date")
    df = df.drop_duplicates("date").set_index("date")
    for col in ("open", "high", "low", "volume"):
        if col not in df.columns:
            df[col] = np.nan
    df = df.reindex(cal)
    c, o, h, l, v = (df["close"].astype(float), df["open"].astype(float),
                     df["high"].astype(float), df["low"].astype(float),
                     df["volume"].astype(float))
    if c.notna().sum() < MIN_OBS:
        return None
    ret = np.log(c).diff()
    ret = ret.where(ret.abs() <= sjh.SPLIT_SCREEN)
    out = pd.DataFrame(index=cal)
    out["close"] = c
    out["volume"] = v
    out["ret"] = ret
    out["gap"] = (o / c.shift(1) - 1.0)
    out["pos_range"] = (c - l) / (h - l).replace(0, np.nan)
    out["vol_z"] = v / v.rolling(252, min_periods=120).median()
    out["vol_trend"] = v.rolling(5, min_periods=3).mean() / \
        v.rolling(60, min_periods=30).mean()
    dvol = c * v
    out["turn_z"] = dvol / dvol.rolling(252, min_periods=120).median()
    rv = ret.rolling(20, min_periods=15).std()
    out["rv20"] = rv / rv.rolling(252, min_periods=120).median()
    out["dd52"] = c / c.rolling(252, min_periods=120).max() - 1.0
    for w in (5, 20, 60):
        out[f"mom{w}"] = np.log(c) - np.log(c.shift(w))
    out["amihud"] = (ret.abs() / dvol.replace(0, np.nan)).apply(np.log)
    out["amihud"] = out["amihud"].replace([np.inf, -np.inf], np.nan)
    out["_sym"] = f.stem
    return out


def load_jump_scores(data):
    """symbol -> date -> lagged jump scores (abs2, up, dn)."""
    scores = {}
    for label, fn in (("abs2", "set_jump_risk_scores.csv"),
                      ("up", "set_jump_risk_scores_up.csv"),
                      ("dn", "set_jump_risk_scores_dn.csv")):
        p = data / fn
        if not p.exists():
            continue
        df = pd.read_csv(p, parse_dates=["date"],
                         usecols=["date", "symbol", "score_h5"])
        for sym, g in df.groupby("symbol"):
            s = scores.setdefault(sym, pd.DataFrame(index=cal_global))
            s[label] = g.set_index("date")["score_h5"].reindex(cal_global)
    return scores


def deciles(s, y):
    """Return decile stats for pooled (s, y) after dropping NaNs."""
    m = s.notna() & y.notna() & s.index.isin(y.index)
    d = pd.DataFrame({"s": s[m], "y": y[m]})
    if len(d) < 500:
        return None
    try:
        d["q"] = pd.qcut(d["s"].rank(method="first"), 10, labels=False)
    except ValueError:
        return None
    g = d.groupby("q")["y"].agg(["mean", "count"])
    p_pos = d.groupby("q")["y"].apply(lambda x: (x > 0).mean())
    spread = g["mean"].iloc[-1] - g["mean"].iloc[0]
    p_diff = p_pos.iloc[-1] - p_pos.iloc[0]
    return {"n": int(len(d)), "ic": float(d["s"].corr(d["y"],
                                                    method="spearman")),
            "spread_bp": float(spread * 1e4),
            "decile_means_bp": [float(x * 1e4) for x in g["mean"]],
            "p_pos_spread": float(p_diff),
            "top_minus_bot_pos": float(p_pos.iloc[-1] - p_pos.iloc[0])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    args = ap.parse_args()
    data = Path(args.data)

    idx = sjh.load_index_close(data, "set.csv")
    cal = idx.index.sort_values()
    global cal_global
    cal_global = cal

    files = sorted((data / "set_pit_stocks").glob("*.csv"))
    panels = []
    for f in files:
        try:
            p = build_symbol_panel(f, cal)
            if p is not None:
                panels.append(p)
        except Exception as e:
            print(f"  skip {f.stem}: {e}", file=sys.stderr)
    print(f"  panels: {len(panels)} symbols", file=sys.stderr)

    # fwd returns per symbol
    for p in panels:
        for name, h in FWDS.items():
            p[name] = np.log(p["close"]) - np.log(p["close"].shift(-h))

    feat_cols = ["vol_z", "vol_trend", "turn_z", "rv20", "dd52",
                 "mom5", "mom20", "mom60", "gap", "pos_range", "amihud"]

    # jump scores (lag-1 already: scores are computed on t-1 features? No —
    # risk_scores score_h5 is P(|ret_{t+1..t+5}| large) using info at t.
    # For direction eval we join score at t-1 vs fwd from t to be PIT-safe;
    # hazard script already lags internally per its methodology, but to be
    # conservative we shift by 1 here as well? The score at date d predicts
    # window d+1..d+5 -> joining to fwd5 at d is correct PIT (no leak).
    jump = load_jump_scores(data)

    results = {"features": feat_cols + ["jump_abs2", "jump_up", "jump_dn"],
               "fwds": list(FWDS), "cells": {}}

    for p in panels:
        sym = p["_sym"].iloc[0]
        # attach jump scores for this symbol
        if sym in jump:
            js = jump[sym]
            for col in ("abs2", "up", "dn"):
                if col in js.columns:
                    p[f"jump_{col}"] = js[col]
        for fname in results["features"]:
            if fname not in p.columns:
                continue
            for tname in FWDS:
                key = f"{fname}|{tname}"
                r = deciles(p[fname], p[tname])
                if r:
                    results["cells"].setdefault(key, []).append(r)

    # aggregate per feature x fwd
    agg = {}
    for key, rs in results["cells"].items():
        fname, tname = key.split("|")
        n = sum(r["n"] for r in rs)
        # pooled IC across all name-days: concat not trivial per-name;
        # approximate by n-weighted mean of per-name ICs + spread
        w = np.array([r["n"] for r in rs], float)
        ic = float(np.average([r["ic"] for r in rs], weights=w))
        spread = float(np.average([r["spread_bp"] for r in rs],
                                  weights=w))
        agg.setdefault(fname, {})[tname] = {
            "names": len(rs), "n": int(n), "ic_wmean": ic,
            "spread_bp_wmean": spread}
    results["agg"] = agg

    # ---- robustness: liquidity split + per-year IC for key features ----
    # median dollar volume per symbol over its sample
    med_dvol = {}
    for p in panels:
        med_dvol[p["_sym"].iloc[0]] = float(
            (p["close"] * p.get("volume", np.nan)).median()) \
            if "volume" in p else np.nan
    med = pd.Series(med_dvol).dropna()
    if len(med):
        liq_cut = med.quantile(0.5)
        liquid = set(med[med >= liq_cut].index)
        illiquid = set(med[med < liq_cut].index)
        key_feats = ["pos_range", "vol_z", "turn_z", "gap", "mom20",
                     "mom60", "vol_trend", "amihud"]
        robust = {}
        for tag, syms in (("liquid", liquid), ("illiquid", illiquid)):
            sub = [p for p in panels if p["_sym"].iloc[0] in syms]
            for fname in key_feats:
                for tname in ("fwd5", "fwd10"):
                    ics, ns = [], []
                    for p in sub:
                        if fname not in p.columns:
                            continue
                        m = p[fname].notna() & p[tname].notna()
                        if m.sum() < 500:
                            continue
                        ic = p.loc[m, fname].corr(p.loc[m, tname],
                                                  method="spearman")
                        if np.isfinite(ic):
                            ics.append(ic)
                            ns.append(int(m.sum()))
                    if ics:
                        w = np.array(ns, float)
                        robust.setdefault(fname, {})[f"{tname}_{tag}"] = {
                            "names": len(ics), "n": int(sum(ns)),
                            "ic_wmean": float(np.average(ics,
                                                         weights=w))}
        # per-year pooled IC for pos_range + vol_z + turn_z (fwd5)
        for fname in ("pos_range", "vol_z", "turn_z"):
            chunks = []
            for p in panels:
                if fname not in p.columns:
                    continue
                chunks.append(pd.DataFrame(
                    {"f": p[fname], "y": p["fwd5"]}))
            if not chunks:
                continue
            big = pd.concat(chunks)
            big["yr"] = big.index.year
            py = {}
            for y, g in big.groupby("yr"):
                g = g.dropna()
                if len(g) < 2000:
                    continue
                ic = g["f"].corr(g["y"], method="spearman")
                if np.isfinite(ic):
                    py[int(y)] = float(ic)
            robust[f"{fname}_fwd5_ic_by_year"] = py
        results["robust"] = robust

    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(json.dumps(results, indent=1))

    # markdown summary
    lines = ["# Direction-feature scan — price/volume + jump scores",
             "",
             f"Generated {pd.Timestamp.now():%Y-%m-%d %H:%M} — OPS-3580",
             f"Universe: {len(panels)} symbols, calendar "
             f"{cal[0]:%Y-%m-%d}..{cal[-1]:%Y-%m-%d}",
             "",
             "IC = n-weighted mean per-symbol Spearman(feature, fwd ret).",
             "spread_bp = n-weighted mean of (top-decile mean - bottom-decile",
             "mean) fwd return, bp. Positive spread = feature's high decile",
             "outperforms low decile.",
             "",
             "| feature | fwd | n | IC | spread_bp |",
             "|---|---|---|---|---|"]
    order = sorted(agg.items(),
                   key=lambda kv: -max(abs(v["fwd5"]["spread_bp_wmean"])
                                       for v in [kv[1]] if "fwd5" in v))
    for fname, d in order:
        for tname in FWDS:
            if tname not in d:
                continue
            c = d[tname]
            lines.append(f"| {fname} | {tname} | {c['n']} | "
                         f"{c['ic_wmean']:+.4f} | {c['spread_bp_wmean']:+.1f} |")

    rob = results.get("robust") or {}
    if rob:
        lines += ["", "## Robustness — liquidity split (fwd5/fwd10 IC)", "",
                  "| feature | fwd5 liquid | fwd5 illiquid | fwd10 liquid | "
                  "fwd10 illiquid |", "|---|---|---|---|---|"]
        for fname in ("pos_range", "vol_z", "turn_z", "gap", "mom20",
                      "mom60", "vol_trend", "amihud"):
            d = rob.get(fname) or {}
            def _ic(k):
                v = (d.get(k) or {}).get("ic_wmean")
                return f"{v:+.4f}" if v is not None else "—"
            lines.append(f"| {fname} | {_ic('fwd5_liquid')} | "
                         f"{_ic('fwd5_illiquid')} | {_ic('fwd10_liquid')} | "
                         f"{_ic('fwd10_illiquid')} |")
        for fname in ("pos_range", "vol_z", "turn_z"):
            ym = rob.get(f"{fname}_fwd5_ic_by_year") or {}
            if ym:
                lines.append(f"- `{fname}` fwd5 IC by year: " +
                             " ".join(f"{y}:{v:+.3f}" for y, v in ym.items()))
    Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_md).write_text("\n".join(lines) + "\n")
    print(f"wrote {args.out_json} + {args.out_md}", file=sys.stderr)


if __name__ == "__main__":
    main()
