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

    out["trade_signals"] = trade_signals
    out["event_signals"] = event_signals
    out["diagnostics"] = diagnostics

    n_trade = sum(1 for v in trade_signals.values() if v.get("n"))
    n_pos = sum(1 for v in trade_signals.values()
                if v.get("n") and v.get("avg_pct", 0) > 0)
    out["meta"]["hypotheses"] = n_trade
    out["meta"]["net_positive"] = n_pos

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

    print("\n== bias labels -> fwd20 (event study, gross) ==")
    ev = event_signals["bias_labels_fwd20"]
    u = ev["_unconditional"]
    print(f"{'(all days)':<18} {u['n']:>5} {'':>6} {'':>13} "
          f"{u['avg_pct']:>7} {'':>7} {'':>6} {'':>5} {'':>7} {'':>7}")
    for lab, m in ev["labels"].items():
        ci = f"{m['win_ci95'][0]}-{m['win_ci95'][1]}"
        print(f"{lab:<18} {m['n']:>5} {m['win']:>6} {ci:>13} "
              f"{m['avg_pct']:>7} {'':>7} {'':>6} {'':>5} {'':>7} "
              f"{'':>7}  vs base {m['vs_base_avg']:+.2f}")

    print("\n== diagnostics (gross, non-directional) ==")
    for k, v in diagnostics.items():
        print(f"  {k}: {json.dumps(v)[:180]}")

    print(f"\n{n_trade} tradeable hypotheses scored; "
          f"{n_pos} net-positive after costs. "
          f"Diagnostics reported separately.")
    print("wrote data/benchmark.json")


if __name__ == "__main__":
    main()
