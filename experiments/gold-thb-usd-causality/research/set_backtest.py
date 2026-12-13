#!/usr/bin/env python3
"""SET strategy backtest — card set-trading-strategy (OPS-2222).

Candidate strategy families on daily SET-family index closes, all
THB-denominated, long-only, ~0.15% cost per side (ETF-like friction):

  A) trend-pullback : long when close > SMA200 AND r5 <= 0
                      exit when r5 > +3% OR close < SMA200
  B) mean-revert    : long when r5 <= -3% (oversold snapback)
                      exit when r5 >= +3% OR 10 days held
  C) gold-analog    : buy r5 <= 0 & USD/THB below its med20 (baht weak
                      = foreign bid); sell r5 > +3% & USD/THB above
  D) dual-mom       : long SET when SET 6m return > 0 AND USD/THB 6m
                      return < 0 (SET up + baht weak = foreign inflow)
  E) buy-hold       : benchmark

Sentiment variants (card sentiment-backfill-backtest, PRE-REGISTERED
before scoring — multiple-comparison discipline). Sentiment series =
data/news_sentiment_set_hist.csv (GDELT backfill, date,score,n_headlines;
score in [-1,+1] trailing-window mean). --sentiment PATH loads it;
SENT_FLOOR env (default 0.10, same as score_window.py). LOOKAHEAD:
the sentiment row dated T is shifted one trading day before joining —
decisions at close of day i see sentiment dated <= i-1 (sentiment day
T usable for T+1 decisions only).

  F) dual_mom_sentgate : D entry vetoed when sent < -floor (bearish
                      news blocks new entries); D exit unchanged.
  G) dual_mom_sentaug  : |sent| >= floor -> sentiment calls it
                      (long if sent>0 else flat); else dual-mom stands.
  H) sent_solo         : long when sent >= floor else flat — isolates
                      whether sentiment alone beats buy-hold.

Runs on each index csv present in data/ (set, set50, set100, sethd,
mai, tdex-set50). Prints a table + writes data/set_backtest_results.json.

Run on tony-dell: .venv/bin/python set_backtest.py
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).parent.parent / "data"
COST = 0.0015          # per side
SPIKE = 0.03           # +3% 5d spike -> take profit (gold convention)
DIP = 0.0              # r5 <= 0 dip buy
OVERSOLD = -0.03       # mean-reversion trigger
MAX_HOLD_MR = 10       # mean-reversion max hold (days)
SENT_FLOOR = float(os.environ.get("SENT_FLOOR", "0.10"))


def load(fn, col="close"):
    df = pd.read_csv(DATA / fn, parse_dates=["date"], index_col="date")
    return df[col].astype(float).sort_index()


def load_sentiment(path, index):
    """Sentiment CSV (date,score,n_headlines) -> Series on the trading-day
    index, ffilled, then shifted one trading day: the row dated T is
    usable for T+1 decisions only (lookahead guard). NaN before first
    covered day = neutral (variants degenerate to base)."""
    if not path or not Path(path).exists():
        return None
    s = pd.read_csv(path, parse_dates=["date"])
    if s.empty:
        return None
    s = (s.dropna(subset=["score"])
         .set_index("date")["score"].astype(float).sort_index())
    return s.reindex(index, method="ffill").shift(1)


def prep(px, thb=None, opn=None):
    df = pd.DataFrame(index=px.index)
    df["px"] = px
    if opn is not None:
        # next-open fills need the open print; missing opens fall back
        # to that day's close (rare; keeps the series NaN-free)
        df["open"] = opn.reindex(px.index, method="ffill").fillna(px)
    df["r5"] = px.pct_change(5)
    df["sma200"] = px.rolling(200).mean()
    df["mom6m"] = px.pct_change(126)
    if thb is not None:
        t = thb.reindex(px.index, method="ffill")
        df["thb"] = t
        df["thb_med20"] = t.rolling(20).median()
        df["thb_below"] = t < df["thb_med20"]
        df["thb_mom6m"] = t.pct_change(126)
    return df.dropna(subset=["r5"])


def simulate(df, entry_fn, exit_fn, fill="close"):
    """Long-only daily sim. Signal at close of day i -> position earns
    returns from day i+1. Costs applied per transition. Returns metrics.

    fill="close":      transact at the signal day's close print.
    fill="next-open":  transact at next session's open — signal at close
                       i fills at open i+1. Entry day earns open->close,
                       exit day earns prevclose->open (overnight gap
                       only). Point-in-time conservative convention.
    """
    px = df["px"].to_numpy(dtype=float)
    n = len(px)
    if fill == "next-open":
        op = df["open"].to_numpy(dtype=float)
    else:
        op = None
    rets = np.zeros(n)
    rets[1:] = px[1:] / px[:-1] - 1.0

    target = np.zeros(n)          # desired pos AFTER close of day i
    cur, hold, entry_i = False, 0, -1
    pnls = []
    for i in range(n):
        r = df.iloc[i]
        if not cur and entry_fn(r):
            cur, hold, entry_i = True, 0, i
            target[i] = 1.0
        elif cur:
            hold += 1
            target[i] = 1.0
            if exit_fn(r, hold):
                cur = False
                target[i] = 0.0
                if fill == "next-open":
                    fi, fe = entry_i + 1, i + 1
                    ep = op[fi] if fi < n else px[entry_i]
                    xp = op[fe] if fe < n else px[i]
                    pnls.append(xp / ep - 1.0 - 2 * COST)
                else:
                    pnls.append(px[i] / px[entry_i] - 1.0 - 2 * COST)

    held = np.concatenate([[0.0], target[:-1]])   # pos during day i
    if fill == "next-open":
        prev_held = np.concatenate([[0.0], held[:-1]])
        day_ret = np.zeros(n)
        # entered at today's open: earn open -> close
        m = (held == 1) & (prev_held == 0)
        day_ret[m] = px[m] / op[m] - 1.0
        # carried overnight: earn prev close -> close
        m = (held == 1) & (prev_held == 1)
        day_ret[m] = rets[m]
        # exited at today's open: earn prev close -> open (gap only)
        m = (held == 0) & (prev_held == 1)
        day_ret[m] = op[m] / px[np.maximum(np.where(m)[0] - 1, 0)] - 1.0
        gross = np.cumprod(1.0 + day_ret)
    else:
        gross = np.cumprod(1.0 + held * rets)
    # cost drag: each entry/exit transition
    trans = np.diff(np.concatenate([[0.0], held])) != 0
    eq = gross * np.cumprod(1.0 - COST * trans.astype(float))

    dr = pd.Series(np.diff(np.log(eq)), index=df.index[1:])
    yrs = (df.index[-1] - df.index[0]).days / 365.25
    tot = eq[-1] / eq[0] - 1.0
    cagr = (1 + tot) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    sharpe = dr.mean() / dr.std() * np.sqrt(252) if dr.std() else np.nan
    peak = np.maximum.accumulate(eq)
    dd = (eq / peak - 1.0).min()
    return dict(ret=round(float(tot), 3), cagr=round(float(cagr), 3),
                sharpe=round(float(sharpe), 2), maxdd=round(float(dd), 3),
                trades=len(pnls),
                win=round(float(np.mean([p > 0 for p in pnls])), 2)
                if pnls else None)


def _mtf_ok(r, gate):
    """Entry allowed only if MTF score >= gate; NaN/warmup -> 0 (neutral)."""
    s = r.get("mtf_score")
    if s is None or (isinstance(s, float) and np.isnan(s)):
        s = 0.0
    return float(s) >= gate


def _sent_col(df):
    """Row-level sentiment accessor; NaN-safe."""
    def f(r):
        s = r.get("sent")
        return np.nan if s is None else float(s)
    return f


def _sent_ok(sent, floor=-SENT_FLOOR):
    """No bearish-news veto: NaN (pre-coverage) counts as neutral."""
    return pd.isna(sent) or sent >= floor


def _sent_strong(sent):
    return pd.notna(sent) and abs(sent) >= SENT_FLOOR


def strategies(df, mtf_gate=None, fill="close"):
    out = {}
    out["A_trend_pullback"] = simulate(
        df,
        lambda r: r["px"] > r["sma200"] and r["r5"] <= DIP,
        lambda r, h: r["r5"] > SPIKE or r["px"] < r["sma200"],
        fill=fill)
    out["B_mean_revert"] = simulate(
        df,
        lambda r: r["r5"] <= OVERSOLD,
        lambda r, h: r["r5"] >= SPIKE or h >= MAX_HOLD_MR,
        fill=fill)
    if "thb_below" in df.columns:
        out["C_gold_analog"] = simulate(
            df,
            lambda r: r["r5"] <= DIP and bool(r["thb_below"]),
            lambda r, h: (r["r5"] > SPIKE and not bool(r["thb_below"]))
            or r["px"] < r["sma200"],
            fill=fill)
        out["D_dual_mom"] = simulate(
            df,
            lambda r: (not np.isnan(r.get("mom6m", np.nan))
                       and r["mom6m"] > 0
                       and r.get("thb_mom6m", 0) < 0),
            lambda r, h: r["px"] < r["sma200"],
            fill=fill)
        # --- pre-registered sentiment variants (see module docstring) ---
        if "sent" in df.columns:
            sv = _sent_col(df)
            dm_entry = lambda r: (not np.isnan(r.get("mom6m", np.nan))
                                  and r["mom6m"] > 0
                                  and r.get("thb_mom6m", 0) < 0)
            out["F_dual_mom_sentgate"] = simulate(
                df,
                lambda r: dm_entry(r) and _sent_ok(sv(r)),
                lambda r, h: r["px"] < r["sma200"]
                or not _sent_ok(sv(r)),
                fill=fill)
            out["G_dual_mom_sentaug"] = simulate(
                df,
                lambda r: (_sent_strong(sv(r)) and sv(r) > 0)
                or (not _sent_strong(sv(r)) and dm_entry(r)
                    and _sent_ok(sv(r))),
                lambda r, h: (_sent_strong(sv(r)) and sv(r) < 0)
                or r["px"] < r["sma200"],
                fill=fill)
            out["H_sent_solo"] = simulate(
                df,
                lambda r: _sent_strong(sv(r)) and sv(r) > 0,
                lambda r, h: not (_sent_strong(sv(r)) and sv(r) > 0),
                fill=fill)
    # buy-hold on same window
    px = df["px"]
    yrs = (df.index[-1] - df.index[0]).days / 365.25
    ret = px.iloc[-1] / px.iloc[0] - 1
    out["E_buy_hold"] = dict(
        ret=round(ret, 3), cagr=round((1 + ret) ** (1 / yrs) - 1, 3),
        sharpe=None, maxdd=round((px / px.cummax() - 1).min(), 3),
        trades=1, win=None)
    if mtf_gate is not None and "mtf_score" in df.columns:
        g = lambda r: _mtf_ok(r, mtf_gate)
        out["A_trend_pullback_mtf"] = simulate(
            df,
            lambda r: r["px"] > r["sma200"] and r["r5"] <= DIP and g(r),
            lambda r, h: r["r5"] > SPIKE or r["px"] < r["sma200"],
            fill=fill)
        out["B_mean_revert_mtf"] = simulate(
            df,
            lambda r: r["r5"] <= OVERSOLD and g(r),
            lambda r, h: r["r5"] >= SPIKE or h >= MAX_HOLD_MR,
            fill=fill)
        if "thb_below" in df.columns:
            out["C_gold_analog_mtf"] = simulate(
                df,
                lambda r: r["r5"] <= DIP and bool(r["thb_below"]) and g(r),
                lambda r, h: (r["r5"] > SPIKE and not bool(r["thb_below"]))
                or r["px"] < r["sma200"],
                fill=fill)
            out["D_dual_mom_mtf"] = simulate(
                df,
                lambda r: (not np.isnan(r.get("mom6m", np.nan))
                           and r["mom6m"] > 0
                           and r.get("thb_mom6m", 0) < 0 and g(r)),
                lambda r, h: r["px"] < r["sma200"],
                fill=fill)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mtf-gate", type=float, default=None,
                    help="add *_mtf variants: entries require mtf_score >= N")
    ap.add_argument("--fill", choices=["close", "next-open"],
                    default="close",
                    help="execution convention: signal-close fill (default, "
                         "mildly optimistic) or next-session open (PIT)")
    ap.add_argument("--sentiment", default=None,
                    help="sentiment CSV (date,score,n_headlines) enabling "
                         "F/G/H variants; default "
                         "data/news_sentiment_set_hist.csv when present")
    a = ap.parse_args()
    sent_path = a.sentiment or str(DATA / "news_sentiment_set_hist.csv")
    thb = load("usd_thb.csv") if (DATA / "usd_thb.csv").exists() else None
    results = {}
    for fn in ["set.csv", "set50.csv", "set100.csv", "sethd.csv",
               "mai.csv", "tdex-set50.csv"]:
        p = DATA / fn
        if not p.exists():
            continue
        name = fn.replace(".csv", "")
        px = load(fn)
        opn = load(fn, "open") if a.fill == "next-open" else None
        df = prep(px, thb, opn)
        sent = load_sentiment(sent_path, df.index)
        cov_start = None
        if sent is not None:
            df["sent"] = sent
            n_cov = int(sent.notna().sum())
            cov_start = sent.first_valid_index()
            print(f"   sentiment: {sent_path} covered_days={n_cov} "
                  f"floor={SENT_FLOOR} cov_start={cov_start.date()}")
        if a.mtf_gate is not None:
            sys.path.insert(0, str(Path(__file__).parent.parent / "live"))
            import mtf as mtf_mod
            df = df.join(mtf_mod.mtf_features(df, col="px"))
        # warmup: need sma200 + thb med20 -> restrict to last ~10y for
        # comparable modern-regime window AND full history separately
        res = {}
        res["full"] = strategies(df, mtf_gate=a.mtf_gate, fill=a.fill)
        df10 = df[df.index >= df.index[-1] - pd.DateOffset(years=10)]
        res["y10"] = strategies(df10, mtf_gate=a.mtf_gate, fill=a.fill)
        if cov_start is not None:
            # covered-window eval: rows retain indicators computed on
            # full history (no warmup loss); simulate starts flat —
            # apples-to-apples vs D/E on the same sentiment-covered span
            dfc = df[df.index >= cov_start]
            res["cov"] = strategies(dfc, mtf_gate=a.mtf_gate, fill=a.fill)
        results[name] = res
        print(f"== {name} ({df.index[0].date()} -> {df.index[-1].date()})")
        for strat, m in res["y10"].items():
            print("   %-18s ret=%6.1f%% cagr=%5.1f%% sharpe=%5s "
                  "maxdd=%6.1f%% n=%d" %
                  (strat, m["ret"] * 100, (m["cagr"] or 0) * 100,
                   m["sharpe"], m["maxdd"] * 100, m["trades"]))
        if "cov" in res:
            print(f"   -- covered window {cov_start.date()} -> "
                  f"{df.index[-1].date()}")
            for strat, m in res["cov"].items():
                print("   %-18s ret=%6.1f%% cagr=%5.1f%% sharpe=%5s "
                      "maxdd=%6.1f%% n=%d" %
                      (strat, m["ret"] * 100, (m["cagr"] or 0) * 100,
                       m["sharpe"], m["maxdd"] * 100, m["trades"]))
    (DATA / "set_backtest_results.json").write_text(
        json.dumps(results, indent=2))
    print("wrote data/set_backtest_results.json")


if __name__ == "__main__":
    main()
