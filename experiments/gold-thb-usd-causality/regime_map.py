#!/usr/bin/env python3
"""Gold edge regime map — where/when does the paper-trade rule make money.

Card edge-exhaust-gold-regime-map (OPS-2541), program edge-exhaust-program.
Replays live/paper_trade.py run() over the full daily history with the MTF
overlay joined (live/mtf.py), then attributes daily strategy P&L to lagged
regime state. Question: is the edge a regime-conditional mean-reversion
story (tradeable differently) or noise?

Method:
- instrument: 1 baht-weight gold bar, xau_thb_bg = xau*thb*0.4729
- cost_rt = 0.0012 (measured YLG round-trip, charged half per side)
- daily strategy P&L = change in economic wealth = cumulative realized
  CONVERT pnl + open-position mark-to-market. This fixes the artificial
  mark reset in raw diff(mtm_thb): while FLAT the ledger carries the last
  realized pnl as mtm, so diff() books a spurious -pnl on every BUY day.
- buy-and-hold benchmark = daily diff of xau_thb_bg; excess = strategy
  wealth change minus bench change (timing value-add vs passive 1 bar).
- regime = LAGGED mtf_score (the score known at the prior close, matching
  the no-lookahead convention in live/mtf.py) bucketed
  <=-2 / (-2,0] / (0,2] / >2; plus per-TF states mtf_w/m/q/y, thb_state,
  r5_xau quintile, vol5 tercile, and a DXY 50d-MA regime when
  <ev>/dxy_1d.csv exists.

Data: pt.LAB / pt.EV default to this checkout's data/ dir; override with
GOLD_LAB / GOLD_EV env vars — e.g. point GOLD_LAB at the live tony-dell
checkout and GOLD_EV at ~/gold-eval/data for gc_f_daily_vol.csv (vol5)
and dxy_1d.csv. Both are optional enrichments; the core run needs only
xau_usd.csv, usd_thb.csv, xau_usd_ohlc.csv.

Usage (from repo root):
    GOLD_LAB=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
    GOLD_EV=~/gold-eval/data \
    python3 experiments/gold-thb-usd-causality/regime_map.py \
        --out docs/reports/edge-exhaust/gold-regime-map-2026-12-15.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "live"))

import paper_trade as pt  # noqa: E402
import mtf as mtf_mod  # noqa: E402

START = "2015-06-01"
COST_RT = 0.0012
MS_BINS = [-np.inf, -2, 0, 2, np.inf]
MS_LABELS = ["<=-2", "(-2,0]", "(0,2]", ">2"]
OOS_DIR = Path.home() / "gold-eval/paper"


def r3(x, nd=3):
    """Round or None — keeps JSON strict (no NaN literals)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) or np.isinf(v) else round(v, nd)


def load_frames():
    pt.LAB = Path(os.environ.get("GOLD_LAB", HERE / "data"))
    pt.EV = Path(os.environ.get("GOLD_EV", HERE / "data"))
    df = pt.load()
    feats = mtf_mod.mtf_features(df)
    return df.join(feats), feats


def add_wealth(led):
    """Attach realized_cum / open_mtm / wealth / d_wealth / d_bh columns.

    Works on any paper_trade ledger (main run or OOS CSV): a row whose
    action is CONVERT->FLAT carries that round-trip's pnl_thb in mtm_thb;
    LONG/USD_LEG rows mark the open position; FLAT rows carry only the
    last realized pnl (NOT cumulative), so wealth must be rebuilt."""
    led = led.copy()
    led["date"] = pd.to_datetime(led["date"])
    led = led.set_index("date").sort_index()
    for c in ("mtf_score", "mtf_w", "mtf_m", "mtf_q", "mtf_y"):
        if c in led:
            led[c + "_lag"] = pd.to_numeric(led[c], errors="coerce").shift(1)
    conv = led["action"].astype(str).str.startswith("CONVERT")
    led["realized_step"] = np.where(conv, pd.to_numeric(
        led["mtm_thb"], errors="coerce"), 0.0)
    led["realized_cum"] = led["realized_step"].cumsum()
    in_pos = led["pos"].isin(["LONG", "USD_LEG"])
    led["open_mtm"] = np.where(in_pos, pd.to_numeric(
        led["mtm_thb"], errors="coerce"), 0.0)
    led["wealth"] = led["realized_cum"] + led["open_mtm"]
    led["d_wealth"] = led["wealth"].diff()
    led["in_pos"] = in_pos
    return led


def attach_bench(led, df):
    bg = df["xau_thb_bg"].reindex(led.index)
    led["d_bh"] = bg.diff()
    led["gold_ret"] = bg.pct_change()
    led["px_bg"] = bg
    return led


def bucket_stats(led, col, labels=None, bins=None):
    """Per-bucket: n days, strategy THB/day, buy-hold THB/day, excess,
    in-pos rate, gold daily return."""
    if bins is None:
        bins, labels = MS_BINS, MS_LABELS
    b = pd.cut(pd.to_numeric(led[col], errors="coerce"),
               bins=bins, labels=labels)
    g = led.groupby(b, observed=True).agg(
        n=("d_wealth", "size"),
        strat_d=("d_wealth", "mean"),
        bh_d=("d_bh", "mean"),
        gold_ret=("gold_ret", "mean"),
        in_pos=("in_pos", "mean"))
    out = {}
    for k, v in g.iterrows():
        out[str(k)] = dict(
            n=int(v["n"]),
            strat_thb_d=r3(v["strat_d"]),
            bh_thb_d=r3(v["bh_d"]),
            excess_thb_d=r3(v["strat_d"] - v["bh_d"]),
            gold_ret_pct_d=r3(v["gold_ret"] * 100, 4),
            in_pos_pct=r3(v["in_pos"] * 100, 1))
    return out


def tf_state_stats(led, tf):
    col = f"mtf_{tf}_lag"
    if col not in led:
        return None
    g = led.groupby(pd.to_numeric(led[col], errors="coerce"),
                    dropna=False).agg(
        n=("d_wealth", "size"), strat_d=("d_wealth", "mean"),
        bh_d=("d_bh", "mean"))
    return {str(k): dict(n=int(v["n"]),
                         strat_thb_d=r3(v["strat_d"]),
                         bh_thb_d=r3(v["bh_d"]),
                         excess_thb_d=r3(v["strat_d"] - v["bh_d"]))
            for k, v in g.iterrows()}


def episodes(mask):
    """Consecutive-day runs of a boolean daily mask -> list of (start, end, n)."""
    runs, start = [], None
    for i, v in enumerate(mask.fillna(False).astype(bool)):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def score_episodes(led):
    """Episode table for the extreme-low-score regime (the claimed edge)."""
    ms = pd.to_numeric(led["mtf_score_lag"], errors="coerce")
    out = {}
    for name, m in (("ms<=-2", ms <= -2), ("ms<=0", ms <= 0),
                    ("ms>2", ms > 2)):
        rows = []
        idx = led.index
        for a, b in episodes(m.reindex(idx)):
            sub = led.iloc[a:b + 1]
            rows.append(dict(
                start=str(idx[a].date()), end=str(idx[b].date()),
                days=int(b - a + 1),
                strat_thb=round(float(sub["d_wealth"].sum()), 1),
                bh_thb=round(float(sub["d_bh"].sum()), 1),
                gold_ret_pct=round(float(sub["gold_ret"].sum()) * 100, 2)))
        out[name] = dict(n_episodes=len(rows), episodes=rows)
    return out


def per_year(led):
    led = led.copy()
    led["year"] = led.index.year
    b = pd.cut(pd.to_numeric(led["mtf_score_lag"], errors="coerce"),
               bins=MS_BINS, labels=MS_LABELS)
    piv = led.pivot_table(index="year", columns=b, values="d_wealth",
                          aggfunc="mean", observed=True)
    return {str(k): {str(kk): (None if pd.isna(vv) else round(float(vv), 3))
                     for kk, vv in v.items()}
            for k, v in piv.iterrows()}


def variant_grid(d):
    """Baseline + gate/sell-max variants incl. INVERTED-score conditions.

    `d` already carries the mtf_* feature columns. Inverted buy gate
    'ms <= X' is expressed as negating mtf_score and requiring negated
    >= -X (paper_trade has no <= buy gate; negation is exact because the
    gate is a single threshold compare). Same trick inverts
    mtf_sell_max."""
    variants = (
        [("base", {})]
        + [(f"gate{g}", {"gate": g}) for g in (-3, -1.5, 0, 1.5, 3)]
        + [(f"sellmax{sm}", {"sell_max": sm}) for sm in (-3, -1, 0, 3, 5)]
        + [(f"inv-buy<={g}", {"neg": True, "gate": -g})
           for g in (-3, -2, -1, 0, 1, 2, 3)]
        + [(f"sm{sm}-trail{t}", {"sell_max": sm, "trail": t})
           for sm in (3, 5) for t in (15, 25)]
        + [(f"sm{sm}-mh{h}", {"sell_max": sm, "maxhold": h})
           for sm in (3, 5) for h in (365, 730)]
    )
    grid = []
    for name, kw in variants:
        d2 = d
        if kw.get("neg"):
            d2 = d.copy()
            d2["mtf_score"] = -d2["mtf_score"]
        led, trades = pt.run(d2, START, mtf_gate=kw.get("gate"),
                             mtf_sell_max=kw.get("sell_max"),
                             trail_pct=kw.get("trail"),
                             max_hold_days=kw.get("maxhold"),
                             cost_rt=COST_RT)
        w = add_wealth(led)
        s = pt.summarize(led, trades)
        grid.append(dict(
            variant=name,
            n_trades=s["n_trades"], n_rt=s["n_roundtrips"],
            win_rate=s["win_rate"],
            realized_thb=s["total_pnl_thb"],
            open_mtm_thb=r3(w["open_mtm"].iloc[-1], 1),
            total_wealth_thb=r3(w["wealth"].iloc[-1], 1),
            strat_thb_d=r3(w["d_wealth"].mean()),
            bench_pct=s["buyhold_xau_thb_bg_ret"],
            pct_in_pos=r3(w["in_pos"].mean() * 100, 1),
            final_pos=s["final_pos"]))
    return grid


def oos_crosscheck(df, feats):
    out = {}
    for f in sorted(OOS_DIR.glob("ledger_oos*.csv")):
        try:
            ol = pd.read_csv(f)
            ol["date"] = pd.to_datetime(ol["date"])
            ol = ol.set_index("date", drop=False)
            if "mtf_score" not in ol.columns:
                ff = feats.join(df[["xau_thb_bg"]])
                ol = ol.join(ff[[c for c in ff.columns
                                 if c.startswith("mtf_")]], how="left")
            w = add_wealth(ol)
            w = attach_bench(w, df)
            sc = w.get("mtf_score_lag", w.get("mtf_score"))
            stats = bucket_stats(w, "mtf_score_lag" if "mtf_score_lag" in w
                                 else "mtf_score")
            stats["_meta"] = dict(
                file=f.name,
                start=str(w.index[0].date()), end=str(w.index[-1].date()),
                days=len(w),
                wealth_end=round(float(w["wealth"].iloc[-1]), 1),
                ms_values=sorted(set(pd.to_numeric(
                    sc, errors="coerce").dropna().round(2))))
            out[f.stem] = stats
        except Exception as e:  # noqa: BLE001 - report, don't die
            out[f.stem] = f"ERR {e}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=None,
                    help="write JSON here (default: stdout only)")
    ap.add_argument("--skip-grid", action="store_true")
    ap.add_argument("--skip-oos", action="store_true")
    a = ap.parse_args()

    d, feats = load_frames()
    if a.end:
        d = d[d.index <= pd.Timestamp(a.end)]
    led, trades = pt.run(d, a.start, cost_rt=COST_RT)
    w = add_wealth(led)
    w = attach_bench(w, d)

    out = {"meta": dict(
        start=a.start, end=str(w.index[-1].date()),
        days=len(w), cost_rt=COST_RT,
        lab=str(pt.LAB), ev=str(pt.EV))}

    out["baseline"] = dict(
        days=len(w),
        wealth_end_thb=round(float(w["wealth"].iloc[-1]), 1),
        strat_thb_d=round(float(w["d_wealth"].mean()), 3),
        bh_thb_d=round(float(w["d_bh"].mean()), 3),
        pct_in_pos=round(float(w["in_pos"].mean()) * 100, 1),
        bench_pct=round(float(
            d["xau_thb_bg"].reindex(w.index).iloc[-1]
            / d["xau_thb_bg"].reindex(w.index).iloc[0] - 1) * 100, 2),
        n_trades=len([t for t in trades if t["side"] == "BUY"]),
        n_rt=len([t for t in trades if t.get("side") == "CONVERT"]))

    out["by_lagged_mtf_score"] = bucket_stats(w, "mtf_score_lag")
    # position mix per score bucket — where the excess-vs-bh comes from:
    # FLAT days' mean bench move shows which regimes the strategy sits
    # out of the biggest up-days (adverse selection of the sell rule).
    mix = w.groupby(pd.cut(pd.to_numeric(w["mtf_score_lag"],
                                         errors="coerce"),
                           bins=MS_BINS, labels=MS_LABELS),
                    observed=True)["pos"].value_counts(normalize=True) \
        .unstack().round(3)
    out["pos_mix_by_ms"] = {str(k): {str(kk): (None if pd.isna(vv)
                                               else float(vv))
                                     for kk, vv in v.items()}
                            for k, v in mix.iterrows()}
    for tf in ("w", "m", "q", "y"):
        s = tf_state_stats(w, tf)
        if s:
            out[f"by_mtf_{tf}"] = s

    for st in sorted(w["thb_state"].dropna().unique()):
        out[f"thb_state={st}"] = bucket_stats(
            w[w["thb_state"] == st], "mtf_score_lag")

    w["r5q"] = pd.qcut(pd.to_numeric(w["r5_xau"], errors="coerce"), 5,
                       labels=False, duplicates="drop")
    piv = w.pivot_table(
        index="r5q",
        columns=pd.cut(pd.to_numeric(w["mtf_score_lag"], errors="coerce"),
                       bins=MS_BINS, labels=MS_LABELS),
        values="d_wealth", aggfunc="mean", observed=True)
    out["strat_thb_d_by_r5q_x_ms"] = {
        str(k): {str(kk): (None if pd.isna(vv) else round(float(vv), 3))
                 for kk, vv in v.items()} for k, v in piv.iterrows()}

    v5num = pd.to_numeric(w["vol5"], errors="coerce") \
        if "vol5" in w else pd.Series(np.nan, index=w.index)
    if v5num.notna().any():
        w["volq"] = pd.qcut(v5num, 3,
                            labels=["low", "mid", "high"], duplicates="drop")
        out["vol5_coverage"] = dict(
            first=str(w.index[v5num.notna()][0].date()),
            n=int(v5num.notna().sum()))
        for vq in ("low", "mid", "high"):
            sub = w[w["volq"] == vq]
            out[f"vol5={vq}"] = bucket_stats(sub, "mtf_score_lag")
        # standalone vol regime (all score buckets pooled)
        gv = w.groupby(w["volq"], observed=True).agg(
            n=("d_wealth", "size"), strat_d=("d_wealth", "mean"),
            bh_d=("d_bh", "mean"))
        out["vol5_regime_all"] = {
            str(k): dict(n=int(v["n"]),
                         strat_thb_d=round(float(v["strat_d"]), 3),
                         bh_thb_d=round(float(v["bh_d"]), 3),
                         excess_thb_d=round(float(v["strat_d"] - v["bh_d"]), 3))
            for k, v in gv.iterrows()}

    dxy_p = pt.EV / "dxy_1d.csv"
    if dxy_p.exists():
        dxy = pd.read_csv(dxy_p)
        dxy["date"] = pd.to_datetime(dxy["ts"], unit="s")
        s = dxy.set_index("date")["close"].astype(float).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        reg = pd.Series(np.where(s > s.rolling(50).mean(),
                                 "dxy_high", "dxy_low"), index=s.index)
        w["dxy_reg"] = reg.reindex(w.index, method="ffill")
        for dr in ("dxy_high", "dxy_low"):
            out[f"dxy={dr}"] = bucket_stats(w[w["dxy_reg"] == dr],
                                            "mtf_score_lag")

    out["episodes"] = score_episodes(w)
    out["strat_thb_d_by_year_x_ms"] = per_year(w)

    if not a.skip_grid:
        out["variant_grid"] = variant_grid(d)
    if not a.skip_oos:
        out["oos_crosscheck"] = oos_crosscheck(d, feats)

    txt = json.dumps(out, indent=1, default=str, allow_nan=False)
    if a.out:
        Path(a.out).write_text(txt + "\n")
        print(f"wrote {a.out}")
    else:
        print(txt)


if __name__ == "__main__":
    main()
