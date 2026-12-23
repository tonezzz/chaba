#!/usr/bin/env python3
"""benchmark.py — unified signal scorecard for the gold lab.

Every directional signal evaluated so far, re-scored under one
metric set so results are comparable:

  trade signals  — entry/exit sims, pnl net of 0.1% round-trip cost
  bias events    — daily call_bias() label -> fwd-20d return
                   (event study; overlapping windows, so mean/win
                   reported, not compounding)
  diagnostics    — non-directional reads (session edge, volume
                   spikes, VWAP deviation, VA breaks) reported
                   gross; not counted as tradeable hypotheses

Per-signal metrics: n, win% + Wilson 95% CI, avg net/trade,
compounded total, max drawdown, exposure, buy-hold over same span,
first/second-half and pre/post-2021 splits.

The footer counts every directional hypothesis scored — the honest
base rate for "edge vs noise" given how many variants we've tried.

Run: .venv/bin/python benchmark.py   (pandas required)
Writes: data/benchmark.json
"""
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT))
# eval_intraday/eval_structure moved to research/ in ffb971cd but are
# still production deps of this daily-job scorecard — keep them importable.
sys.path.append(str(ROOT / "research"))

# Canonical point-in-time rules live in the eval_* modules; this
# harness re-scores them (their main()s are __main__-guarded).
from eval_bias import label_row
from eval_intraday import (backtest_pairs, load_sessions,
                           two_neg_ny, vwap_fade)
from eval_structure import value_area as va_from_bars
import eval_vah
import eval_vah_daily

TC = 0.001            # 0.1% round-trip, GC futures (~1-2 ticks + slip)
BIN = 10.0
Z = 1.96              # Wilson CI z-score


# ------------------------------------------------------------------
# metrics
# ------------------------------------------------------------------

def wilson(wins, n):
    """Wilson score interval for a win rate, returned in percent."""
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    den = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / den
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / den
    return [round(max(0.0, c - h) * 100, 1),
            round(min(1.0, c + h) * 100, 1)]


def score_trades(trades, span_ret=None, span_bars=None):
    """trades: [{'date','pnl','held'?}] with pnl a net fraction.

    Returns the standard metric block; splits by median trade date
    (h1/h2) and by the 2021 regime boundary when the span crosses it.
    """
    if not trades:
        return {"n": 0}
    pnls = np.array([t["pnl"] for t in trades], dtype=float)
    dates = pd.to_datetime([t["date"] for t in trades])
    eq = np.cumprod(1 + pnls)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    wins = int((pnls > 0).sum())
    out = {
        "n": int(len(pnls)),
        "win": round(float((pnls > 0).mean() * 100), 1),
        "win_ci95": wilson(wins, len(pnls)),
        "avg_pct": round(float(pnls.mean() * 100), 3),
        "total_pct": round(float((eq[-1] - 1) * 100), 1),
        "maxdd_pct": round(dd * 100, 1),
    }
    held = [t.get("held") for t in trades]
    if span_bars and all(h is not None for h in held):
        out["exposure_pct"] = round(
            100.0 * float(sum(held)) / span_bars, 1)
    if span_ret is not None:
        out["bh_pct"] = round(span_ret * 100, 1)

    def _blk(mask):
        sub = pnls[mask]
        if len(sub) < 3:
            return None
        e = np.cumprod(1 + sub)
        return {"n": int(len(sub)),
                "win": round(float((sub > 0).mean() * 100), 1),
                "total_pct": round(float((e[-1] - 1) * 100), 1)}

    med = pd.Series(dates).median()
    dmask = np.asarray(dates <= med)
    for name, mask in (("h1", dmask), ("h2", ~dmask)):
        b = _blk(mask)
        if b:
            out[name] = b
    for name, lo, hi in (("pre-2021", None, pd.Timestamp("2021-01-01")),
                         ("2021+", pd.Timestamp("2021-01-01"), None)):
        m = np.ones(len(dates), dtype=bool)
        if lo is not None:
            m &= np.asarray(dates >= lo)
        if hi is not None:
            m &= np.asarray(dates < hi)
        b = _blk(m)
        if b:
            out[name] = b
    return out


def score_equity(dates, net, bh=None):
    """Position-model scorecard: net = daily strategy returns
    (fraction, cost-adjusted, 0 = flat) aligned to dates.

    Unlike score_trades there is no trade list — exposure, compounding,
    vol and Sharpe are the honest metrics for always-on signals."""
    net = np.asarray(net, dtype=float)
    ok = ~np.isnan(net)
    if int(ok.sum()) < 60:
        return {"n_days": 0}
    d = pd.to_datetime(pd.Series(dates))[ok].reset_index(drop=True)
    r = net[ok]
    eq = np.cumprod(1 + r)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    sd = float(r.std())
    out = {
        "n_days": int(len(r)),
        "exposure_pct": round(100.0 * float((r != 0).mean()), 1),
        "total_pct": round(float((eq[-1] - 1) * 100), 1),
        "maxdd_pct": round(dd * 100, 1),
        "ann_vol_pct": round(sd * math.sqrt(252) * 100, 1),
        "sharpe": round(float(r.mean() / sd * math.sqrt(252)), 2)
                  if sd > 0 else None,
    }
    if bh is not None:
        out["bh_pct"] = round(bh * 100, 1)

    def _tot(mask):
        sub = r[mask]
        if len(sub) < 20:
            return None
        return round(float((np.cumprod(1 + sub)[-1] - 1) * 100), 1)

    med = d.median()
    out["h1_pct"] = _tot((d <= med).values)
    out["h2_pct"] = _tot((d > med).values)
    for name, m in (("pre-2021", d < pd.Timestamp("2021-01-01")),
                    ("2021+", d >= pd.Timestamp("2021-01-01"))):
        t = _tot(m.values)
        if t is not None:
            out[name] = t
    return out


def score_events(events):
    """events: [{'date','label','fwd'}] -> per-label forward-return
    stats vs the unconditional baseline. No compounding (windows
    overlap); win% gets a Wilson CI."""
    df = pd.DataFrame(events)
    if df.empty:
        return {"n": 0}
    base = df["fwd"]
    out = {"_unconditional": {
        "n": int(len(df)),
        "avg_pct": round(float(base.mean() * 100), 3),
        "win": round(float((base > 0).mean() * 100), 1)}}
    out["labels"] = {}
    for lab, g in df.groupby("label"):
        f = g["fwd"]
        out["labels"][lab] = {
            "n": int(len(g)),
            "avg_pct": round(float(f.mean() * 100), 3),
            "med_pct": round(float(f.median() * 100), 3),
            "win": round(float((f > 0).mean() * 100), 1),
            "win_ci95": wilson(int((f > 0).sum()), len(f)),
            "vs_base_avg": round(
                float((f.mean() - base.mean()) * 100), 3)}
    return out


# ------------------------------------------------------------------
# data loaders
# ------------------------------------------------------------------

def load_daily_close():
    df = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return pd.to_numeric(df["close"], errors="coerce").dropna()


def load_1h_volume():
    """GC=F 1h bars, volume-complete, positional index, 'date' col."""
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.dropna(subset=["volume"]).sort_values("ts")
    df = df.reset_index(drop=True)
    df["date"] = df["ts"].dt.date
    return df


def load_daily_ohlcv():
    cache = DATA / "gc_f_daily_ohlcv.csv"
    df = pd.read_csv(cache, parse_dates=["date"], index_col="date")
    df.index = pd.DatetimeIndex(df.index).tz_localize(None)
    return df


# ------------------------------------------------------------------
# trade-signal collectors (return [{'date','pnl','held'?}])
# ------------------------------------------------------------------

def trades_from_df(pdf, date_col="date", pnl_col="pnl", held_col=None):
    out = []
    for _, r in pdf.iterrows():
        t = {"date": str(r[date_col]), "pnl": float(r[pnl_col])}
        if held_col and held_col in pdf.columns:
            t["held"] = int(r[held_col])
        out.append(t)
    return out


def sig_vah_1h(df1h):
    dates = sorted(df1h["date"].unique())
    raw = eval_vah.run_period(df1h, dates)
    return [{"date": t["date"], "pnl": t["pnl"],
             "held": t["held_bars"]} for t in raw]


def sig_two_neg_ny(ss, sess_bars):
    t = two_neg_ny(ss)
    out = []
    for _, r in t.iterrows():
        held = sess_bars.get((r["date"], "NY"))
        out.append({"date": r["date"], "pnl": float(r["pnl"]),
                    "held": held})
    return out


def sig_mom_grid(ss, sess_bars):
    """Session momentum follow/fade across the 3 thresholds x 2 dirs —
    the same 6-cell grid eval_intraday scored."""
    out = {}
    for thr in (0.003, 0.005, 0.01):
        for follow, name in ((True, "follow"), (False, "fade")):
            t = backtest_pairs(ss, thr, follow)
            key = f"mom_{name}_{int(round(thr * 1000))}bp"
            trades = []
            for _, r in t.iterrows():
                held = sess_bars.get((r["date"], r["sess"]))
                trades.append({"date": r["date"], "pnl": float(r["pnl"]),
                               "held": held})
            out[key] = trades
    return out


def sig_vwap_fade():
    t = vwap_fade()
    return [{"date": r["date"], "pnl": float(r["pnl"])}
            for _, r in t.iterrows()]


def sig_vwap_mom(df1h):
    """VWAP-deviation MOMENTUM (contrarian of vwap_fade): |dev| > 2%
    from rolling-24-bar VWAP -> enter WITH the deviation, exit on
    |dev| < 0.5% or 24-bar timeout. Rule per sim_week.py, at 1h."""
    df = df1h.copy()
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(24, min_periods=12).sum()
    vv = df["volume"].rolling(24, min_periods=12).sum()
    df["vwap"] = pv / vv
    df["dev"] = df["close"] / df["vwap"] - 1
    trades, pos, entry_i = [], 0, None
    for i, r in df.iterrows():
        if np.isnan(r["dev"]):
            continue
        if pos == 0 and abs(r["dev"]) > 0.02:
            pos = 1 if r["dev"] > 0 else -1
            entry_i = i
        elif pos != 0:
            if abs(r["dev"]) < 0.005 or i - entry_i >= 24:
                trades.append({
                    "date": str(r["ts"].date()),
                    "pnl": pos * (r["close"] /
                                  df.loc[entry_i, "close"] - 1) - TC,
                    "held": int(i - entry_i)})
                pos = 0
    if pos != 0:
        r = df.iloc[-1]
        trades.append({
            "date": str(r["ts"].date()),
            "pnl": pos * (r["close"] /
                          df.loc[entry_i, "close"] - 1) - TC,
            "held": int(len(df) - 1 - entry_i)})
    return trades


def sig_vah_daily():
    df = load_daily_ohlcv()
    raw = eval_vah_daily.run(df)
    pos = {d.date().isoformat(): i for i, d in enumerate(df.index)}
    out = []
    for t in raw:
        i = pos[t["date"]]
        out.append({"date": t["date"], "pnl": t["pnl"],
                    "held": int(t["exit_i"] - (i + 1))})
    return out, df


# ------------------------------------------------------------------
# event-study signal (daily bias labels)
# ------------------------------------------------------------------

def sig_bias_events():
    close = load_daily_close()
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    ret = close.pct_change()
    r5 = ret.rolling(5).sum() * 100
    r20 = ret.rolling(20).sum() * 100
    fwd20 = close.shift(-20) / close - 1
    rows = []
    for i, (dt, px) in enumerate(close.items()):
        if np.isnan(sma200.iloc[i]) or np.isnan(r20.iloc[i]):
            continue
        rows.append({
            "date": dt.strftime("%Y-%m-%d"),
            "label": label_row(px, sma50.iloc[i], sma200.iloc[i],
                               r5.iloc[i], r20.iloc[i]),
            "fwd": fwd20.iloc[i]})
    return score_events(pd.DataFrame(rows).dropna(subset=["fwd"])
                        .to_dict("records"))


# ------------------------------------------------------------------
# diagnostics (non-directional; gross, not counted as hypotheses)
# ------------------------------------------------------------------

def diag_sessions(ss):
    edge = ss.groupby("sess")["ret"].agg(["mean", "count"])
    edge["win"] = ss.groupby("sess")["ret"].apply(lambda x: (x > 0).mean())
    return {k: {"avg_pct": round(v["mean"] * 100, 3),
                "win": round(v["win"] * 100, 1),
                "n": int(v["count"])}
            for k, v in edge.iterrows()}


def diag_structure(df1h):
    """Ports eval_structure.py's three diagnostics verbatim."""
    df = df1h.copy()
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(24, min_periods=12).sum()
    vv = df["volume"].rolling(24, min_periods=12).sum()
    df["vwap"] = pv / vv
    df["dvol"] = df.groupby("date")["volume"].transform("sum")
    daily = df.groupby("date").tail(1).reset_index(drop=True)
    dates = sorted(daily["date"].unique())
    dvol_med = daily["dvol"].rolling(20, min_periods=10).median()
    daily["dvol_x"] = daily["dvol"] / dvol_med
    out = {}

    def _fwd(i, days):
        fut = df.iloc[i + 1: i + 1 + days * 24]
        if len(fut) < days * 20:
            return None
        return {"ret": fut["close"].iloc[-1] / df.loc[i, "close"] - 1,
                "rng": (fut["high"].max() - fut["low"].min())
                / df.loc[i, "close"]}

    # vol_spike -> next-day |ret| / range
    res = {}
    for name, sub in (("spike", daily[daily["dvol_x"] > 1.5]),
                      ("normal", daily[(daily["dvol_x"] <= 1.5)
                                       & daily["dvol_x"].notna()])):
        rets, rngs = [], []
        for _, r in sub.iterrows():
            i = df.index[df["ts"] == r["ts"]][0]
            f = _fwd(i, 1)
            if f:
                rets.append(f["ret"]); rngs.append(f["rng"])
        if rets:
            res[name] = {"n": len(rets),
                         "avg_abs_ret": round(np.mean(np.abs(rets)) * 100, 3),
                         "avg_range": round(np.mean(rngs) * 100, 3)}
    out["vol_spike_nextday"] = res

    # vwap_dev buckets -> P(revert within 24h) + fwd24
    dev = (daily["close"] / daily["vwap"] - 1).abs()
    buckets = {}
    for lo, hi, name in [(0, .003, "lt0.3"), (.003, .01, "0.3-1"),
                         (.01, .02, "1-2"), (.02, 9, "gt2")]:
        sub = daily[(dev >= lo) & (dev < hi)]
        if len(sub) < 10:
            continue
        rev, fw = [], []
        for _, r in sub.iterrows():
            i = df.index[df["ts"] == r["ts"]][0]
            fut = df.iloc[i + 1: i + 25]
            if len(fut) < 20:
                continue
            v = r["vwap"]
            rev.append(bool(((fut["low"] <= v) if r["close"] > v
                             else (fut["high"] >= v)).any()))
            fw.append(fut["close"].iloc[-1] / r["close"] - 1)
        if rev:
            buckets[name] = {"n": len(rev),
                             "revert_24h": round(np.mean(rev) * 100, 1),
                             "fwd24_avg": round(np.mean(fw) * 100, 3)}
    out["vwap_dev_buckets"] = buckets

    # va_break -> next-3d follow-through, long VAH vs short VAL
    breaks = {}
    va_hist = {}
    for d in dates:
        if d not in va_hist:
            prior = [x for x in dates if x < d][-10:]
            pb = df[df["date"].isin(prior)]
            va_hist[d] = va_from_bars(pb) if len(pb) > 200 else None
        va = va_hist[d]
        db = df[df["date"] == d]
        if va is None or db.empty:
            continue
        last = db.iloc[-1]
        if last["close"] > va[0]:
            breaks[str(d)] = 1
        elif last["close"] < va[1]:
            breaks[str(d)] = -1
    fwd_long, fwd_short = [], []
    for _, r in daily.iterrows():
        d = str(r["date"])
        if d not in breaks:
            continue
        i = df.index[df["ts"] == r["ts"]][0]
        fut = df.iloc[i + 1: i + 73]
        if len(fut) < 60:
            continue
        ret = fut["close"].iloc[-1] / r["close"] - 1
        (fwd_long if breaks[d] == 1 else fwd_short).append(
            breaks[d] * ret)

    def _s(x):
        if not x:
            return {"n": 0}
        return {"n": len(x),
                "avg": round(np.mean(x) * 100, 3),
                "win": round(np.mean(np.array(x) > 0) * 100, 1)}
    out["va_break_fwd3d"] = {"long_VAH": _s(fwd_long),
                             "short_VAL": _s(fwd_short),
                             "n_breaks": len(breaks)}
    return out


# ------------------------------------------------------------------
# position-model signals (daily macro drivers -> dir * next-day ret)
# ------------------------------------------------------------------

def macro_frame():
    """Gold daily close aligned with macro series on gold's dates.

    Macro values are back-filled (ffill) so a gold trading day always
    sees the latest published observation — point-in-time safe."""
    gold = load_daily_close()
    out = pd.DataFrame({"gold": gold})
    for fname, key in (("real10y.csv", "real10y"), ("dxy.csv", "dxy"),
                       ("zq.csv", "zq"), ("vix.csv", "vix"),
                       ("fed_balance.csv", "walcl")):
        p = DATA / fname
        if not p.exists():
            continue
        s = pd.read_csv(p, parse_dates=["date"]).set_index("date")
        s = pd.to_numeric(s["close"], errors="coerce").sort_index()
        out[key] = s.reindex(gold.index, method="ffill")
    return out


def pos_returns(df, direction, cost=TC):
    """Daily net returns for a -1/0/+1 position series.

    Earns dir_t * ret_{t+1}; pays half the round-trip cost on every
    unit of position change (entry or exit = TC/2)."""
    g = df["gold"]
    ret = g.pct_change().shift(-1)
    d = direction.reindex(df.index).fillna(0.0)
    turnover = d.diff().abs().fillna(d.abs())
    return d * ret - (cost / 2) * turnover


def macro_position_signals(df):
    """Pre-registered directional hypotheses from the gold driver
    map. Thresholds are domain-fixed, not fitted:

      real10y  — DFII10 20d change; |Δ|>15bp -> short gold when
                 yields rise, long when they fall (core driver)
      dxy      — dollar index 20d return; |r|>2% -> fade the dollar
                 (USD up -> short gold, USD down -> long)
      zq       — fed funds futures 20d return; |r|>0.3pt (~30bp of
                 policy repricing) -> long gold when cuts are
                 priced in, short when hikes are
      vix      — VIX > 25 -> long gold (safe-haven bid; asymmetric,
                 no short leg — low VIX has no gold signal)
      walcl    — Fed balance sheet 13w pct change; |chg|>1% ->
                 long when liquidity expanding, short when QT
    """
    out = {}
    idx = df.index

    d = df["real10y"].diff(20)
    dir_ = pd.Series(0.0, index=idx)
    dir_[d < -0.15] = 1.0
    dir_[d > 0.15] = -1.0
    out["real10y_20d"] = pos_returns(df, dir_)

    r = df["dxy"].pct_change(20)
    dir_ = pd.Series(0.0, index=idx)
    dir_[r < -0.02] = 1.0    # dollar weak -> long gold
    dir_[r > 0.02] = -1.0   # dollar strong -> short gold
    out["dxy_20d"] = pos_returns(df, dir_)

    r = df["zq"].pct_change(20)
    dir_ = pd.Series(0.0, index=idx)
    dir_[r > 0.003] = 1.0   # ZQ up = cuts priced -> long gold
    dir_[r < -0.003] = -1.0
    out["zq_20d"] = pos_returns(df, dir_)

    dir_ = (df["vix"] > 25).astype(float)
    out["vix_spike"] = pos_returns(df, dir_)

    r = df["walcl"].pct_change(65)   # ~13 weeks
    dir_ = pd.Series(0.0, index=idx)
    dir_[r > 0.01] = 1.0
    dir_[r < -0.01] = -1.0
    out["walcl_13w"] = pos_returns(df, dir_)

    # composite: z-score of each driver's 20d move (rolling 252d,
    # point-in-time), summed — both tailwind => |z_sum|>1 position.
    # Gold-bullish = -(z_real10y + z_dxy): yields down + USD down.
    zr = df["real10y"].diff(20)
    zd = df["dxy"].pct_change(20)
    z_r = (zr - zr.rolling(252, min_periods=126).mean()) / \
        zr.rolling(252, min_periods=126).std()
    z_d = (zd - zd.rolling(252, min_periods=126).mean()) / \
        zd.rolling(252, min_periods=126).std()
    z_sum = z_r + z_d
    dir_ = pd.Series(0.0, index=idx)
    dir_[z_sum < -1.0] = 1.0    # drivers jointly tailwind gold
    dir_[z_sum > 1.0] = -1.0   # jointly headwind
    out["macro_composite"] = pos_returns(df, dir_)
    return out


def macro_agreement_events(df):
    """Event study: do real10y and DXY agree or disagree, and does
    gold's fwd-20d return differ by state? Signs of the 20d changes;
    'both_tailwind' = yields falling AND dollar falling."""
    zr = df["real10y"].diff(20)
    zd = df["dxy"].pct_change(20)
    fwd20 = df["gold"].pct_change(20).shift(-20)
    rows = []
    for i in range(len(df)):
        a, b = zr.iloc[i], zd.iloc[i]
        f = fwd20.iloc[i]
        if np.isnan(a) or np.isnan(b) or np.isnan(f):
            continue
        if a < 0 and b < 0:
            lab = "both_tailwind"
        elif a > 0 and b > 0:
            lab = "both_headwind"
        else:
            lab = "mixed"
        rows.append({"date": str(df.index[i].date()),
                     "label": lab, "fwd": f})
    return score_events(rows)


def diag_cot():
    """COT managed-money net positioning extremes -> next-week gold.

    For each weekly report: mm_net = mm_long - mm_short, percentile
    vs trailing 156 reports (~3y). Extreme deciles vs middle — does
    speculative positioning extremes predict gold's next 5 days?"""
    p = DATA / "cot_gc.csv"
    if not p.exists():
        return None
    cot = pd.read_csv(p, parse_dates=["report_date"])
    cot["mm_net"] = pd.to_numeric(cot["mm_long"]) - \
        pd.to_numeric(cot["mm_short"])
    cot = cot.dropna(subset=["mm_net"]).sort_values("report_date")
    gold = load_daily_close()
    gidx = gold.index
    rows = []
    for _, r in cot.iterrows():
        d = r["report_date"]
        past = cot[cot["report_date"] < d].tail(156)
        if len(past) < 52:
            continue
        pctile = float((past["mm_net"] < r["mm_net"]).mean())
        i0 = gidx.searchsorted(d, side="right")
        i1 = min(i0 + 5, len(gidx) - 1)
        if i1 <= i0 or i0 >= len(gidx):
            continue
        base = gold.iloc[i0 - 1] if i0 > 0 else gold.iloc[i0]
        if not base:
            continue
        rows.append({"pctile": pctile,
                     "fwd5": float(gold.iloc[i1] / base - 1)})
    if len(rows) < 52:
        return {"n": len(rows)}
    df = pd.DataFrame(rows)
    hi = df[df["pctile"] >= 0.9]["fwd5"]
    lo = df[df["pctile"] <= 0.1]["fwd5"]
    mid = df[(df["pctile"] > 0.1) & (df["pctile"] < 0.9)]["fwd5"]

    def _s(x):
        return {"n": int(len(x)),
                "avg_pct": round(float(x.mean() * 100), 3) if len(x)
                else None,
                "win": round(float((x > 0).mean() * 100), 1) if len(x)
                else None}
    return {"n_reports": int(len(df)),
            "mm_net_top_decile": _s(hi),
            "mm_net_mid": _s(mid),
            "mm_net_bottom_decile": _s(lo)}


def diag_gld_flow():
    """GLD tonnage momentum -> next-month gold returns.

    ETF creations/redemptions = institutional flow. Does 20d tonnage
    change predict gold's next 20d? Tercile buckets vs unconditional."""
    p = DATA / "gld_flows.csv"
    if not p.exists():
        return None
    fl = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["tonnes"])
    fl = fl.sort_values("date").reset_index(drop=True)
    fl["flow_mom"] = fl["tonnes"].pct_change(20)
    gold = load_daily_close()
    gidx = gold.index
    rows = []
    for i, r in fl.iterrows():
        if pd.isna(r["flow_mom"]):
            continue
        d = r["date"]
        i0 = gidx.searchsorted(d, side="right")
        i1 = min(i0 + 20, len(gidx) - 1)
        if i1 <= i0 or i0 >= len(gidx):
            continue
        base = gold.iloc[i0 - 1] if i0 > 0 else gold.iloc[i0]
        if not base:
            continue
        rows.append({"flow": float(r["flow_mom"]),
                     "fwd20": float(gold.iloc[i1] / base - 1)})
    if len(rows) < 100:
        return {"n": len(rows)}
    df = pd.DataFrame(rows)
    q1, q2 = df["flow"].quantile([1 / 3, 2 / 3])

    def _s(x):
        return {"n": int(len(x)),
                "avg_pct": round(float(x.mean() * 100), 3),
                "win": round(float((x > 0).mean() * 100), 1)}
    return {"n_days": int(len(df)),
            "flow_outflow_third": _s(df[df["flow"] <= q1]["fwd20"]),
            "flow_flat_third": _s(df[(df["flow"] > q1)
                                     & (df["flow"] <= q2)]["fwd20"]),
            "flow_inflow_third": _s(df[df["flow"] > q2]["fwd20"]),
            "all": _s(df["fwd20"])}


# ------------------------------------------------------------------
# main
# ------------------------------------------------------------------

def main():
    out = {"meta": {
        "generated": datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"),
        "cost_rt": TC,
        "note": ("trade signals net of 0.1% RT; bias events gross "
                 "(overlapping windows); diagnostics gross, "
                 "non-directional")}}

    trade_signals, event_signals, diagnostics = {}, {}, {}

    # ---- daily bias event study (12y) ----
    event_signals["bias_labels_fwd20"] = sig_bias_events()

    # ---- hourly universe (~2y) ----
    ss = load_sessions()
    df1h = load_1h_volume()
    bh_1h = float(df1h["close"].iloc[-1] / df1h["close"].iloc[0] - 1)
    sess_bars = {(r["date"], r["sess"]): int(r["n"])
                 for _, r in ss.iterrows()}

    diagnostics["session_edge"] = diag_sessions(ss)
    diagnostics["structure_1h"] = diag_structure(df1h)
    diagnostics["cot_mm_net"] = diag_cot()
    diagnostics["gld_flow_mom"] = diag_gld_flow()

    trade_signals["vah_break_1h"] = score_trades(
        sig_vah_1h(df1h), span_ret=bh_1h, span_bars=len(df1h))

    tn = sig_two_neg_ny(ss, sess_bars)
    trade_signals["two_neg_ny"] = score_trades(tn, span_ret=bh_1h,
                                               span_bars=len(df1h))

    for key, trades in sig_mom_grid(ss, sess_bars).items():
        trade_signals[key] = score_trades(trades, span_ret=bh_1h,
                                          span_bars=len(df1h))

    trade_signals["vwap_fade_1h"] = score_trades(
        sig_vwap_fade(), span_ret=bh_1h, span_bars=len(df1h))
    trade_signals["vwap_mom_1h"] = score_trades(
        sig_vwap_mom(df1h), span_ret=bh_1h, span_bars=len(df1h))

    # ---- daily VAH break (26y OHLCV) ----
    vd_trades, df_d = sig_vah_daily()
    bh_d = float(df_d["close"].iloc[-1] / df_d["close"].iloc[0] - 1)
    trade_signals["vah_break_1d_26y"] = score_trades(
        vd_trades, span_ret=bh_d, span_bars=len(df_d))

    # ---- macro position signals (daily, ~12y aligned) ----
    mdf = macro_frame()
    position_signals = {}
    if "real10y" in mdf and mdf["real10y"].notna().sum() > 500:
        g = mdf["gold"]
        bh_m = float(g.iloc[-1] / g.iloc[0] - 1)
        for name, net in macro_position_signals(mdf).items():
            position_signals[name] = score_equity(
                mdf.index, net.values, bh=bh_m)
        if "dxy" in mdf:
            event_signals["macro_agreement_fwd20"] = \
                macro_agreement_events(mdf)

    out["trade_signals"] = trade_signals
    out["position_signals"] = position_signals
    out["event_signals"] = event_signals
    out["diagnostics"] = diagnostics

    n_trade = sum(1 for v in trade_signals.values() if v.get("n"))
    n_pos = sum(1 for v in trade_signals.values()
                if v.get("n") and v.get("avg_pct", 0) > 0)
    n_possig = sum(1 for v in position_signals.values()
                   if v.get("n_days") and v.get("total_pct", 0) > 0)
    out["meta"]["hypotheses"] = n_trade + len(position_signals)
    out["meta"]["net_positive"] = n_pos + n_possig

    (DATA / "benchmark.json").write_text(json.dumps(out, indent=2))

    # ---- console scorecard ----
    print(f"== benchmark scorecard ({out['meta']['generated']}) ==")
    print(f"{'signal':<18} {'n':>5} {'win%':>6} {'CI95':>13} "
          f"{'avg%':>7} {'tot%':>7} {'maxDD':>6} {'exp%':>5} "
          f"{'h1tot':>7} {'h2tot':>7} {'bh%':>7}")
    for name, m in trade_signals.items():
        if not m.get("n"):
            print(f"{name:<18} {'0':>5}")
            continue
        ci = f"{m['win_ci95'][0]}-{m['win_ci95'][1]}"
        h1 = m.get("h1", {}).get("total_pct", "-")
        h2 = m.get("h2", {}).get("total_pct", "-")
        exp = m.get("exposure_pct", "-")
        bh = m.get("bh_pct", "-")
        print(f"{name:<18} {m['n']:>5} {m['win']:>6} {ci:>13} "
              f"{m['avg_pct']:>7} {m['total_pct']:>7} "
              f"{m['maxdd_pct']:>6} {str(exp):>5} "
              f"{str(h1):>7} {str(h2):>7} {str(bh):>7}")

    if position_signals:
        print("\n== macro position signals (daily, net of turnover) ==")
        print(f"{'signal':<14} {'days':>5} {'exp%':>6} {'tot%':>7} "
              f"{'maxDD':>6} {'vol%':>6} {'sharpe':>7} {'h1%':>7} "
              f"{'h2%':>7} {'pre21':>7} {'21+':>7} {'bh%':>7}")
        for name, m in position_signals.items():
            if not m.get("n_days"):
                continue
            print(f"{name:<14} {m['n_days']:>5} {m['exposure_pct']:>6} "
                  f"{m['total_pct']:>7} {m['maxdd_pct']:>6} "
                  f"{m['ann_vol_pct']:>6} {str(m['sharpe']):>7} "
                  f"{str(m.get('h1_pct')):>7} {str(m.get('h2_pct')):>7} "
                  f"{str(m.get('pre-2021')):>7} {str(m.get('2021+')):>7} "
                  f"{str(m.get('bh_pct')):>7}")

    for ename, ev in event_signals.items():
        print(f"\n== {ename} (event study, gross) ==")
        u = ev["_unconditional"]
        print(f"{'(all days)':<18} {u['n']:>5} {'':>6} {'':>13} "
              f"{u['avg_pct']:>7} {'':>7} {'':>6} {'':>5} {'':>7} "
              f"{'':>7}")
        for lab, m in ev["labels"].items():
            ci = f"{m['win_ci95'][0]}-{m['win_ci95'][1]}"
            print(f"{lab:<18} {m['n']:>5} {m['win']:>6} {ci:>13} "
                  f"{m['avg_pct']:>7} {'':>7} {'':>6} {'':>5} {'':>7} "
                  f"{'':>7}  vs base {m['vs_base_avg']:+.2f}")

    print("\n== diagnostics (gross, non-directional) ==")
    for k, v in diagnostics.items():
        print(f"  {k}: {json.dumps(v)[:180]}")

    n_hyp = out["meta"]["hypotheses"]
    print(f"\n{n_trade} trade + {len(position_signals)} position "
          f"hypotheses scored; {out['meta']['net_positive']} "
          f"net-positive after costs. Diagnostics reported separately.")
    print("wrote data/benchmark.json")


if __name__ == "__main__":
    main()
