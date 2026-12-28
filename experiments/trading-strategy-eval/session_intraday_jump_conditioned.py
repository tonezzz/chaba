#!/usr/bin/env python3
"""Session-intraday x jump-risk conditioning — card
set-session-intraday-jump-retest (OPS-3536), 2026-12-28.

Question: on hi-jump days (set_jump_risk_scores score_h5 >= 0.75 or
top decile) do the session-intraday momentum signals degrade?

Data:
  * set_jump_risk_scores.csv — per-name daily jump-hazard score
    (experiments/gold-thb-usd-causality/research/set_jump_hazard.py
    phase-2; abs2_h5 label = fwd-5d max |ret| > q98(|ret|)). score_h5 is
    the trailing-252d percentile of the walk-forward OOS probability,
    computed from data THROUGH day t -> legitimately known at close of
    t. We join it LAGGED by one trading day so day-D intraday trades are
    conditioned only on information available before day D opens.
  * set_intraday bars {sym}_bk_{5m,15m,1h}.csv — ICT=UTC+7 session
    labels, same archive/conventions as session_intraday_eval1.py.

Method: replay the registered session-intraday entry rules on 5m/15m
bars (orb first-30min breakout, first-hour momentum cont/rev,
lunch-gap fade/cont + gap-down-long, afternoon close-trend) AND on 1h
(reusing eval1's day_row_1h verbatim for the registered 1h variants).
Split outcomes by jump-score regime; report hit-rate / mean gross+net
bp per regime and the per-date paired hi-minus-lo difference (t over
dates) — day-level pairing controls for market-wide day effects.

Costs: registry 30bp RT flat ((1-0.0015)^2-1), additive on trade
return. Shadow/advisory only — no live wiring, no promotion claim.

Run:
  /tmp/jumpvenv/bin/python \
    experiments/trading-strategy-eval/session_intraday_jump_conditioned.py \
    --scores data/jump-retest/set_jump_risk_scores.csv \
    --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_intraday \
    --out docs/reports/trading-strategy-eval
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from session_intraday_eval1 import (  # noqa: E402
    COST_RT, ICT, day_row_1h, load_bars)

REPO = ROOT.parent.parent
DEFAULT_DATA = (Path.home() / "CascadeProjects" / "chaba-data" /
                "gold-thb-usd-causality" / "data" / "set_intraday")
DEFAULT_SCORES = (Path.home() / "CascadeProjects" / "chaba-data" /
                  "gold-thb-usd-causality" / "data" /
                  "set_jump_risk_scores.csv")
DEFAULT_OUT = REPO / "docs" / "reports" / "trading-strategy-eval"

MORN_END = 13 * 60          # 13:00 label = lunch/pre-open (excluded)
AFT_START = 14 * 60 + 30    # 14:30 label = afternoon continuous open
OR_END = 10 * 60 + 30       # opening range = first 30 min (10:00-10:30)
FH1_END = 11 * 60           # first hour = 10:00-11:00
CT_SIG_END = 16 * 60        # close-trend signal known ~16:00
CT_ENTRY = 16 * 60          # enter at first bar >=16:00
DAY_OPEN_LBL = 10 * 60      # 10:00


# ------------------------------------------------------------- scores ---

def load_scores(path):
    """Return {symbol: DataFrame[date, score_h5_lag, score_h5, ...]}.

    score_*_lag = value on the PREVIOUS trading day (score_t uses data
    through close of t -> only t-1 is knowable at day-t open)."""
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    keep = ["date", "symbol", "sector", "score_h5", "score_emp_h5",
            "score_evt_h5", "streak_h5"]
    df = df[[c for c in keep if c in df.columns]]
    for c in ("score_h5", "score_emp_h5", "score_evt_h5", "streak_h5"):
        if c in df.columns:
            df[c + "_lag"] = df.groupby("symbol")[c].shift(1)
    out = {}
    for sym, g in df.groupby("symbol"):
        out[sym] = g.reset_index(drop=True)
    return out


def regime_of(score):
    """Absolute-regime label on the LAGGED score_h5 (own-history
    trailing percentile: >=0.75 top-quartile, >=0.90 top-decile)."""
    if not np.isfinite(score):
        return "no_score"
    if score >= 0.90:
        return "topdec"
    if score >= 0.75:
        return "hi75"
    if score < 0.50:
        return "lo50"
    return "mid"


def regime4(score):
    """Four-way split for hi-vs-lo contrasts."""
    if not np.isfinite(score):
        return "no_score"
    if score >= 0.90:
        return "topdec"
    if score >= 0.75:
        return "hi"
    if score <= 0.25:
        return "vlo"
    if score < 0.50:
        return "lo"
    return "mid"


# ------------------------------------------------- fine-bar day rows ---

def day_row_fine(g, bar_min):
    """One symbol-day on 5m/15m bars -> gross variant P&L dict.

    Window definitions mirror the registered 15m sensitivity rules
    (session_intraday_eval1.day_row_15m) generalized to any bar size:
    morning continuous = hm < 13:00 ; afternoon = hm >= 14:30 ; OR =
    first 30 min ; fh1 = first hour ; gap = last-morn close -> first
    aft-bar open ; close-trend sig = pm_open -> ~16:00, enter >=16:00.
    day_close = close of last bar of the ICT day.
    """
    g = g.sort_values("ts")
    day_close = float(g["close"].iloc[-1])
    day_open = float(g["open"].iloc[0])
    morn = g[g["hm"] < MORN_END]
    aft = g[g["hm"] >= AFT_START]
    if len(morn) < 3 or len(aft) < 2:
        return None
    # opening range: bars covering 10:00-10:30
    n_or = int(round(30 / bar_min))
    orbars = morn[morn["hm"] < OR_END]
    if (len(orbars) != n_or or int(orbars["hm"].iloc[0]) != DAY_OPEN_LBL
            or int(orbars["hm"].iloc[-1]) != OR_END - bar_min):
        return None
    or_hi = float(orbars["high"].max())
    or_lo = float(orbars["low"].min())
    # post-OR continuous-session scan (skip lunch labels)
    scan = g[(g["hm"] >= OR_END) &
             ((g["hm"] < MORN_END) | (g["hm"] >= AFT_START))]

    row = {"date": g["date"].iloc[0],
           "day_open": day_open, "day_close": day_close,
           "day_ret": day_close / day_open - 1 if day_open else np.nan,
           "n_bars": int(len(g))}

    # orb: first close beyond OR hi/lo -> enter that close, exit close
    orb_dir, orb_entry = 0.0, np.nan
    if or_hi > or_lo:
        for _, bb in scan.iterrows():
            c = float(bb["close"])
            if c > or_hi:
                orb_dir, orb_entry = 1.0, c
                break
            if c < or_lo:
                orb_dir, orb_entry = -1.0, c
                break
    row["orb_pnl"] = (orb_dir * (day_close / orb_entry - 1)
                      if orb_dir != 0 and np.isfinite(orb_entry)
                      and orb_entry else np.nan)

    # fh1: first-hour return, entry at ~11:00 close, exit day close
    fh1_bars = g[(g["hm"] >= DAY_OPEN_LBL) & (g["hm"] < FH1_END)]
    if len(fh1_bars) >= 2 and int(fh1_bars["hm"].iloc[0]) == DAY_OPEN_LBL:
        fh1_ret = float(fh1_bars["close"].iloc[-1]) / day_open - 1 \
            if day_open else np.nan
        entry = float(fh1_bars["close"].iloc[-1])
        if np.isfinite(fh1_ret) and fh1_ret != 0 and entry:
            row["fh1_cont_pnl"] = np.sign(fh1_ret) * (day_close / entry - 1)
            row["fh1_rev_pnl"] = -row["fh1_cont_pnl"]
        else:
            row["fh1_cont_pnl"] = row["fh1_rev_pnl"] = np.nan
    else:
        row["fh1_cont_pnl"] = row["fh1_rev_pnl"] = np.nan

    # lunch gap: last morning close -> first afternoon (>=14:30) open
    morn_close = float(morn["close"].iloc[-1])
    aft_open = float(aft["open"].iloc[0])
    gap = aft_open / morn_close - 1 if morn_close else np.nan
    row["gap"] = gap
    if np.isfinite(gap) and gap != 0 and aft_open:
        pm_ret = day_close / aft_open - 1
        row["gap_fade_pnl"] = -np.sign(gap) * pm_ret
        row["gap_cont_pnl"] = np.sign(gap) * pm_ret
        row["gapdn_long_pnl"] = (day_close / aft_open - 1
                                 if gap < 0 else np.nan)
    else:
        row["gap_fade_pnl"] = row["gap_cont_pnl"] = np.nan
        row["gapdn_long_pnl"] = np.nan

    # close-trend: sig = pm_open -> last bar <16:00; enter >=16:00 open
    sig_bars = aft[aft["hm"] < CT_SIG_END]
    entry_bars = g[g["hm"] >= CT_ENTRY]
    if len(sig_bars) and len(entry_bars):
        sig = float(sig_bars["close"].iloc[-1]) / aft_open - 1 \
            if aft_open else np.nan
        e_open = float(entry_bars["open"].iloc[0])
        if np.isfinite(sig) and sig != 0 and e_open:
            row["close_trend_pnl"] = np.sign(sig) * (day_close / e_open - 1)
        else:
            row["close_trend_pnl"] = np.nan
    else:
        row["close_trend_pnl"] = np.nan
    return row


FINE_VARIANTS = [
    ("orb",          "orb_pnl",          None),
    ("fh1-cont",     "fh1_cont_pnl",     "day_ret"),
    ("fh1-rev",      "fh1_rev_pnl",      "day_ret"),
    ("gap-fade",     "gap_fade_pnl",     None),
    ("gap-cont",     "gap_cont_pnl",     None),
    ("gapdn-long",   "gapdn_long_pnl",   None),
    ("close-trend",  "close_trend_pnl",  None),
]
H1_VARIANTS = [
    ("orb1h",        "orb_pnl",          None),
    ("fh1-cont",     "fh1_cont_pnl",     "rest_ret"),
    ("fh1-rev",      "fh1_rev_pnl",      "rest_ret"),
    ("gap-fade",     "gap_fade_pnl",     "pm_ret"),
    ("gap-cont",     "gap_cont_pnl",     "pm_ret"),
    ("gapdn-long",   "gapdn_long_pnl",   "pm_ret"),
    ("close-trend",  "close_trend_pnl",  "close_win"),
]


# ------------------------------------------------------------- panels ---

def build_fine_panel(data_dir, interval, bar_min, symbols):
    rows = []
    for sym in symbols:
        f = Path(data_dir) / f"{sym.lower()}_bk_{interval}.csv"
        if not f.exists():
            continue
        df = load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_fine(g, bar_min)
            if r:
                r["symbol"] = sym
                rows.append(r)
    p = pd.DataFrame(rows)
    if len(p):
        p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["symbol", "date"]).reset_index(drop=True)


def build_1h_panel(data_dir, symbols):
    rows = []
    for sym in symbols:
        f = Path(data_dir) / f"{sym.lower()}_bk_1h.csv"
        if not f.exists():
            continue
        df = load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_1h(g)
            if r:
                r["symbol"] = sym
                rows.append(r)
    p = pd.DataFrame(rows)
    if len(p):
        p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["symbol", "date"]).reset_index(drop=True)


def attach_scores(panel, scores):
    """Join lagged jump scores + regime labels onto the panel."""
    recs = []
    for sym, g in scores.items():
        gg = g[["date", "symbol", "score_h5", "score_h5_lag",
                "score_emp_h5_lag", "streak_h5_lag"]].copy()
        recs.append(gg)
    sc = pd.concat(recs, ignore_index=True)
    sc.columns = ["date", "symbol", "score_h5", "score_h5_lag",
                  "score_emp_h5_lag", "streak_h5_lag"]
    sc["date"] = pd.to_datetime(sc["date"])
    # score file uses bare ticker (SCB); panel uses same — keep as-is
    p = panel.merge(sc, on=["symbol", "date"], how="left")
    p["regime"] = p["score_h5_lag"].map(regime_of)
    p["regime4"] = p["score_h5_lag"].map(regime4)
    return p


# ------------------------------------------------------------- stats ----

def regime_stats(tr):
    """Pooled symbol-day stats per regime (descriptive) + day-collapsed."""
    out = {}
    for reg, g in tr.groupby("regime"):
        if g["net"].notna().sum() < 5:
            continue
        gg = g.dropna(subset=["net"])
        per_day = gg.groupby("date")["net"].mean()
        a = per_day
        sd = a.std(ddof=1)
        t = a.mean() / (sd / np.sqrt(len(a))) if sd and len(a) > 2 else np.nan
        out[reg] = {
            "n_trades": int(len(gg)),
            "n_days": int(gg["date"].nunique()),
            "gross_bp": float(gg["gross"].mean() * 1e4),
            "net_bp": float(gg["net"].mean() * 1e4),
            "hit_net": float((gg["net"] > 0).mean()),
            "hit_gross": float((gg["gross"] > 0).mean()),
            "day_mean_net_bp": float(a.mean() * 1e4),
            "day_t": float(t) if np.isfinite(t) else None,
        }
    return out


def paired_day_diff(tr, hi_set, lo_set):
    """Per-date mean(net|hi) - mean(net|lo); t over dates with both."""
    diffs = []
    for d, g in tr.groupby("date"):
        hi = g[g["regime"].isin(hi_set)]["net"].dropna()
        lo = g[g["regime"].isin(lo_set)]["net"].dropna()
        if len(hi) >= 1 and len(lo) >= 1:
            diffs.append(float(hi.mean() - lo.mean()))
    diffs = np.array(diffs)
    if len(diffs) < 5:
        return {"n_dates": int(len(diffs)), "mean_diff_bp": None,
                "t": None, "hit_pos": None}
    sd = diffs.std(ddof=1)
    t = diffs.mean() / (sd / np.sqrt(len(diffs))) if sd > 0 else np.nan
    return {"n_dates": int(len(diffs)),
            "mean_diff_bp": float(diffs.mean() * 1e4),
            "median_diff_bp": float(np.median(diffs) * 1e4),
            "t": float(t) if np.isfinite(t) else None,
            "hit_pos": float((diffs > 0).mean())}


def score_variant(panel, pnl_col, label, interval):
    tr = panel[panel[pnl_col].notna()].copy()
    tr["gross"] = tr[pnl_col]
    tr["net"] = tr[pnl_col] + COST_RT
    res = {"label": label, "interval": interval, "pnl_col": pnl_col,
           "n_symbol_days": int(len(panel)),
           "n_trades": int(len(tr)),
           "traded_frac": float(len(tr) / len(panel)) if len(panel) else None,
           "n_dates": int(tr["date"].nunique()) if len(tr) else 0}
    if tr.empty:
        res["verdict_hint"] = "no trades"
        return res
    # regime = scored on LAGGED score; restrict to scored days
    scored = tr[tr["regime"] != "no_score"].copy()
    res["n_scored_trades"] = int(len(scored))
    res["regimes"] = regime_stats(scored) if len(scored) else {}
    # hi75 vs lo50 ; topdec vs (lo+vlo) extremes
    res["paired"] = {
        "hi75_vs_lo50": paired_day_diff(
            scored, {"hi75", "topdec"}, {"lo50"}),
        "topdec_vs_vlo": paired_day_diff(
            scored, {"topdec"}, {"vlo"}),
    }
    # regime-4 view for the extremes contrast
    tr4 = tr.copy()
    tr4["regime"] = tr4["regime4"]
    res["regimes4"] = regime_stats(
        tr4[tr4["regime"] != "no_score"]) if len(tr4) else {}
    res["paired4"] = paired_day_diff(tr4, {"topdec"}, {"vlo"})
    # context: all-trades day-collapsed net (no regime split)
    per_day = tr.groupby("date")["net"].mean()
    sd = per_day.std(ddof=1)
    res["all"] = {
        "n_days": int(len(per_day)),
        "net_bp": float(per_day.mean() * 1e4),
        "hit_net": float((tr["net"] > 0).mean()),
        "day_t": float(per_day.mean() / (sd / np.sqrt(len(per_day))))
        if sd and len(per_day) > 2 else None,
    }
    return res


def regime_realized_check(panel):
    """Does the lagged score regime actually separate realized daily
    |move|? (sanity: hi-jump score -> fatter day moves expected)."""
    d = panel.dropna(subset=["score_h5_lag"]).copy()
    if "day_ret" not in d.columns:
        d["day_ret"] = d["day_close"] / d["day_open"] - 1
    d["abs_day_ret"] = d["day_ret"].abs()
    out = {}
    for reg, g in d.groupby("regime"):
        out[reg] = {"n": int(len(g)),
                    "mean_abs_ret_bp": float(g["abs_day_ret"].mean() * 1e4),
                    "mean_score": float(g["score_h5_lag"].mean())}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", default=str(DEFAULT_SCORES))
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    scores = load_scores(args.scores)
    symbols = sorted(scores.keys())
    print(f"scores: {len(symbols)} symbols from {args.scores}", flush=True)

    panels = {}
    for iv, bar_min in (("5m", 5), ("15m", 15), ("1h", 60)):
        if iv == "1h":
            p = build_1h_panel(args.data, symbols)
        else:
            p = build_fine_panel(args.data, iv, bar_min, symbols)
        panels[iv] = attach_scores(p, scores)
        if iv == "1h" and "lunch_gap" in panels[iv].columns:
            # gapdn-long (revival rule): gap<0 -> long pm_ret; equals
            # gap_fade_pnl on gap-down days (fade of a down gap is long)
            panels[iv]["gapdn_long_pnl"] = panels[iv]["gap_fade_pnl"].where(
                panels[iv]["lunch_gap"] < 0)
        print(f"{iv}: {len(panels[iv])} symbol-days, "
              f"{panels[iv]['symbol'].nunique()} syms, "
              f"{panels[iv]['date'].min().date()} -> "
              f"{panels[iv]['date'].max().date()}", flush=True)

    out = {"meta": {
        "card": "set-session-intraday-jump-retest",
        "date": "2026-12-28",
        "scores": str(args.scores),
        "intraday": str(args.data),
        "score_lag": "score_h5_lag = score shifted 1 trading day "
                     "(score_t uses data through close of t)",
        "regimes": "hi75>=0.75 topdec>=0.90 lo50<0.50 vlo<=0.25 "
                   "(score_h5 = trailing-252d pct of OOS p_abs2_h5)",
        "cost_rt": COST_RT,
        "notes": [
            "5m depth ~28d / 15m ~46d -> provisional; 1h ~490d primary power",
            "paired day-diff = per-date mean(net|hi)-mean(net|lo), t over dates",
            "shadow/advisory only - conditioning diagnostic, not a new "
            "scored variant slate",
        ]},
        "panels": {}, "realized_check": {}, "variants": {}}

    for iv, panel in panels.items():
        p = panel
        out["panels"][iv] = {
            "symbol_days": int(len(p)),
            "symbols": int(p["symbol"].nunique()),
            "first": str(p["date"].min().date()),
            "last": str(p["date"].max().date()),
            "regime_counts": p["regime"].value_counts().to_dict()}
        out["realized_check"][iv] = regime_realized_check(p)
        vlist = H1_VARIANTS if iv == "1h" else FINE_VARIANTS
        for key, pnl_col, _base in vlist:
            r = score_variant(p, pnl_col, key, iv)
            out["variants"][f"{iv}:{key}"] = r
            pair = r.get("paired", {})
            print(f"  {iv:3s} {key:12s} n={r.get('n_trades',0):5d} "
                  f"hi-lo={pair.get('hi75_vs_lo50',{}).get('mean_diff_bp')}bp "
                  f"t={pair.get('hi75_vs_lo50',{}).get('t')}", flush=True)

    out_path = Path(args.out) / "session-intraday-jump-conditioned-2026-12-28.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1, ensure_ascii=False,
                                   default=str))
    print("wrote", out_path)


if __name__ == "__main__":
    main()
