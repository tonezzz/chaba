#!/usr/bin/env python3
"""Trendline God family scorer — reference implementation of the
2026-12-19 phase-0 freeze (card trading-trendline-god-family).

Implements the frozen semantics registered in strategy-registry.json
BEFORE first score:

  * trend-donchian          — T1 Donchian channel breakout
                             (idx-set50/idx-set100/idx-mai + basket-ew)
  * trend-donchian-index    — T4 index-only alias (shares T1 index cells)
  * trend-regression-channel— T2 OLS regression channel pullback-to-mean
  * trend-pivot-trendline   — T3 PHASE-2 GATED: canonical cell
                             implemented for phase-2 (card
                             trading-trendline-phase2-t3-sensitivities,
                             gate met 2026-12-19); retest entry remains
                             a declared variant, not scored.

Frozen rules live in the registry entries — this script is the
reference implementation. Any rule change requires re-registration;
scored cells are exactly the pre-registered grid:

  T1: entry_n {55,120} x exit {donchian-low-10, donchian-low-20,
      atr-trail-3} = 6 cells x 4 expressions = 24 variants
  T2: L {20,60} = 2 cells x 4 expressions = 8 variants

Conventions (frozen, identical across the family):
  * indicators at close t use bars <= t; transitions at close t earn
    from close t -> t+1 (score_wave1.run_mai convention)
  * long-only 100% notional or flat; cost 0.15%/side per |dw|
  * window 2016-01-04 -> data end; split-half sign check at 2021-01-01
  * stock legs: set_pit_stocks_tr tr_close (total-return); indexes are
    price-return (documented caveat)
  * funnel (basket-ew only): PIT liveness <=45d -> top-quintile trailing
    median turnover (252d, >=126 obs) -> tr_close>SMA200 & ATR14 ratio
    >=0.005 -> monthly EW cohort -> basket TR index B; Donchian/T2
    signals run on B's close series uniformly with index legs

Run (needs pandas/numpy; data is gitignored — point --data at the lab
checkout or the shared data tier):

  uv run --no-project --with pandas --with numpy \
    python experiments/trading-strategy-eval/trendline_eval.py \
      --data /path/to/experiments/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval

  # mechanics-only validation (NO performance metrics — safe any time):
  ... trendline_eval.py --data ... --selftest
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gold-thb-usd-causality" / "live"))

import score_wave1 as sw  # noqa: E402  (r2, equity_metrics, IDX, COST_*)
import deflated_sharpe as ds  # noqa: E402  (DSR vs trials.cumulative)

COST = sw.COST_BASKET            # 0.0015 per side per |dw|
START = "2016-01-04"
SPLIT = "2021-01-01"
REGISTERED = "2026-12-19"       # registry freeze date (all family entries)
HOLDOUT_START = "2026-12-19"    # declared forward paper holdout
HOLDOUT_END = "2027-06-30"
LIVE_DAYS = 45
TURNOVER_WIN, TURNOVER_MIN = 252, 126
SMA_N = 200
ATR_N = 14
ATR_FLOOR = 0.005
BENCH_CAL = "set100.csv"
INDEX_CSV = {"idx-set50": "set50.csv", "idx-set100": "set100.csv",
             "idx-mai": "mai.csv"}
T1_N = (55, 120)
T1_EXITS = ("donchian-low-10", "donchian-low-20", "atr-trail-3")
T1_EXIT_M = {"donchian-low-10": 10, "donchian-low-20": 20}
T2_L = (20, 60)
REG_K = 2.0                     # channel half-width in residual sigmas
T3_FRAC = 2                     # 5-bar fractal pivot (i-2..i+2)
T3_ANCHOR = 2                   # last-2 confirmed pivot lows
NW_LAG = 5                      # Newey-West lag for daily active-return t


# ---------------------------------------------------------------------------
# series loading
# ---------------------------------------------------------------------------

def load_index(data_dir, csv_name):
    """Index OHLC frame indexed by date (price-return series)."""
    df = pd.read_csv(Path(data_dir) / csv_name, parse_dates=["date"])
    return df.set_index("date")[["open", "high", "low", "close"]].astype(float) \
        .sort_index()


def atr14(df):
    """ATR14 on OHLC TR; on a close-only frame falls back to |dclose|."""
    if {"high", "low", "close"}.issubset(df.columns):
        h, l, c = df["high"], df["low"], df["close"]
        pc = c.shift(1)
        tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()],
                       axis=1).max(axis=1)
    else:
        tr = df["close"].diff().abs()
    return tr.rolling(ATR_N).mean()


# ---------------------------------------------------------------------------
# signal engines (state machines; all inputs are Series indexed by date)
# ---------------------------------------------------------------------------

def donchian_position(close, n, exit_kind, m=None, atr=None, start=None):
    """Frozen T1 rules -> position Series (1=long,0=flat) + trade list.

    entry: close_t > max(close_{t-N..t-1})
    exits: donchian-low-M  close_t < min(close_{t-M..t-1})
           atr-trail-3     close_t < max(close since entry) - 3*ATR14_t

    start: window start — the state machine is FLAT before it (repo
    convention: position state resets at the scoring window; indicators
    still use full-history bars for warmup).
    """
    c = close.astype(float)
    start_ts = pd.Timestamp(start) if start else None
    pos = pd.Series(0, index=c.index, dtype=int)
    trades = []
    state = 0
    run_max = np.nan
    arr = c.values
    idx = c.index
    atr_v = atr.values if atr is not None else None
    warm = max(n, m or 0, ATR_N if exit_kind == "atr-trail-3" else 0)
    for i in range(len(c)):
        if i < warm or np.isnan(arr[i]):
            continue
        if start_ts is not None and idx[i] < start_ts:
            continue
        px = arr[i]
        if state == 0:
            lvl = np.nanmax(arr[i - n:i])
            if px > lvl:
                state = 1
                run_max = px
                trades.append({"date": str(idx[i].date()),
                               "side": "BUY", "px": round(float(px), 4)})
        else:
            run_max = max(run_max, px)
            if exit_kind == "atr-trail-3":
                a = atr_v[i]
                ex = run_max - 3.0 * a if np.isfinite(a) else np.inf
                hit = px < ex
            else:
                ex = np.nanmin(arr[i - m:i])
                hit = px < ex
            if hit:
                state = 0
                trades.append({"date": str(idx[i].date()),
                               "side": "SELL", "px": round(float(px), 4)})
        pos.iloc[i] = state
    return pos, trades


def _rolling_ols(close, L):
    """Vectorized trailing-L OLS of close on bar index.

    Returns DataFrames slope, fitted (at last bar of window), sigma
    (population residual std). Index aligned to close.index; first
    L-1 rows NaN.
    """
    y = close.astype(float).values
    n = len(y)
    slope = np.full(n, np.nan)
    fitted = np.full(n, np.nan)
    sigma = np.full(n, np.nan)
    x = np.arange(L, dtype=float)
    xbar = x.mean()
    sxx = ((x - xbar) ** 2).sum()
    for i in range(L - 1, n):
        w = y[i - L + 1:i + 1]
        if np.isnan(w).any():
            continue
        ybar = w.mean()
        b = float(((x - xbar) * (w - ybar)).sum() / sxx)
        a = ybar - b * xbar
        fit = a + b * (L - 1)
        resid = w - (a + b * x)
        slope[i] = b
        fitted[i] = fit
        sigma[i] = float(np.sqrt((resid ** 2).mean()))
    idx = close.index
    return (pd.Series(slope, index=idx), pd.Series(fitted, index=idx),
            pd.Series(sigma, index=idx))


def regchannel_position(close, L, start=None):
    """Frozen T2 rules -> position Series + trade list.

    entry: b_t>0 AND close_{t-1}>fitted_{t-1} AND close_t<=fitted_t
           AND close_t>=lower_t
    exit:  b_t<0 OR close_t<lower_t      (lower = fitted - 2*sigma)

    start: window start — state machine FLAT before it (repo
    convention; indicators use full-history bars for warmup).
    """
    c = close.astype(float)
    start_ts = pd.Timestamp(start) if start else None
    slope, fitted, sigma = _rolling_ols(c, L)
    lower = fitted - REG_K * sigma
    pos = pd.Series(0, index=c.index, dtype=int)
    trades = []
    state = 0
    for i in range(1, len(c)):
        if start_ts is not None and c.index[i] < start_ts:
            continue
        d = c.index[i]
        b, f, lo = slope.iloc[i], fitted.iloc[i], lower.iloc[i]
        p0, f0 = c.iloc[i - 1], fitted.iloc[i - 1]
        px = c.iloc[i]
        if np.isnan(px) or np.isnan(b) or np.isnan(f) or np.isnan(lo):
            pos.iloc[i] = state
            continue
        if state == 0:
            if (b > 0 and p0 > f0 and px <= f and px >= lo
                    and not np.isnan(f0)):
                state = 1
                trades.append({"date": str(d.date()), "side": "BUY",
                               "px": round(float(px), 4)})
        else:
            if b < 0 or px < lo:
                state = 0
                trades.append({"date": str(d.date()), "side": "SELL",
                               "px": round(float(px), 4)})
        pos.iloc[i] = state
    return pos, trades


def pivot_trendline_position(df, start=None):
    """Frozen T3 canonical rules -> position Series + trade list.

    df: OHLC frame (index legs only per freeze). Canonical cell =
    5-bar fractal (frac=2) x last-2-pivot anchor x break entry x
    pivot-low exit:

    * pivot low at bar i CONFIRMED at close i+2 when low_i < low_j
      for all j in [i-2, i+2], j != i (strict; NaN comparisons fail
      -> not a pivot). Only confirmed pivots are usable — pivot at
      bar i enters the usable set at bar i+2 (no lookahead).
    * anchor = straight line through the two most recent confirmed
      pivot lows; valid only when its slope > 0; evaluated by
      extension at bar t.
    * entry (canonical break): flat -> long at close t when
      close_t > trendline_value_t.
    * exit: long -> flat at close t when close_t < most recent
      confirmed pivot low.

    start: window start — the state machine is FLAT before it (repo
    convention: position state resets at the scoring window; pivots
    still use full-history bars for warmup). The retest entry is a
    declared variant, NOT implemented here.
    """
    c = df["close"].astype(float)
    lo = df["low"].astype(float)
    n = len(df)
    f = T3_FRAC
    lows = lo.values
    closes = c.values
    idx = df.index
    # confirmed pivot lows over FULL history: (bar_i, low_i, confirm_i)
    piv_bar, piv_low, piv_conf = [], [], []
    for i in range(f, n - f):
        li = lows[i]
        if not np.isfinite(li):
            continue
        ok = True
        for j in range(i - f, i + f + 1):
            if j == i:
                continue
            if not (li < lows[j]):
                ok = False
                break
        if ok:
            piv_bar.append(i)
            piv_low.append(float(li))
            piv_conf.append(i + f)
    pos = pd.Series(0, index=df.index, dtype=int)
    trades = []
    state = 0
    start_ts = pd.Timestamp(start) if start else None
    usable = []                      # confirmed (bar_i, low_i), bar order
    pi = 0
    npiv = len(piv_bar)
    for t in range(n):
        while pi < npiv and piv_conf[pi] <= t:
            usable.append((piv_bar[pi], piv_low[pi]))
            pi += 1
        if start_ts is not None and idx[t] < start_ts:
            pos.iloc[t] = 0
            continue
        px = closes[t]
        if not np.isfinite(px):
            pos.iloc[t] = state
            continue
        if state == 0:
            if len(usable) >= T3_ANCHOR:
                (i1, l1), (i2, l2) = (usable[-T3_ANCHOR], usable[-1])
                slope = (l2 - l1) / (i2 - i1)
                if slope > 0 and px > l2 + slope * (t - i2):
                    state = 1
                    trades.append({"date": str(idx[t].date()),
                                   "side": "BUY",
                                   "px": round(float(px), 4)})
        else:
            if px < usable[-1][1]:
                state = 0
                trades.append({"date": str(idx[t].date()),
                               "side": "SELL",
                               "px": round(float(px), 4)})
        pos.iloc[t] = state
    return pos, trades


# ---------------------------------------------------------------------------
# equity ledgers
# ---------------------------------------------------------------------------

def run_single(close, bench_close, pos, start, end):
    """Long/flat single-instrument ledger — run_mai timing convention:
    position set at close t earns close t -> t+1; 0.15%/side per flip."""
    df = pd.DataFrame({"px": close, "pos": pos}).dropna(subset=["px"])
    df = df[(df.index >= pd.Timestamp(start))]
    if end:
        df = df[df.index <= pd.Timestamp(end)]
    bench = bench_close.reindex(df.index).ffill()
    b0 = float(bench.iloc[0])
    rows, eq, prev_px = [], 1.0, None
    cur = 0
    for d, row in df.iterrows():
        px = float(row["px"])
        if prev_px is not None and cur == 1:
            eq *= px / prev_px
        want = int(row["pos"])
        action = ""
        if want != cur:
            eq *= 1 - COST
            action = "BUY" if want == 1 else "SELL"
            cur = want
        rows.append({"date": str(d.date()), "eq": round(eq, 6),
                     "bench_eq": round(float(bench.loc[d] / b0), 6),
                     "n_hold": cur, "pos": cur, "action": action,
                     "px": round(px, 4),
                     "holdings": "LONG" if cur else ""})
        prev_px = px
    return pd.DataFrame(rows)


def newey_west_t(rets, lag=NW_LAG):
    """t-stat of mean daily returns with Newey-West HAC errors."""
    x = np.asarray([r for r in rets if np.isfinite(r)], dtype=float)
    n = len(x)
    if n < 3:
        return None
    mean = x.mean()
    u = x - mean
    s2 = float((u * u).sum() / n)
    for lag_i in range(1, min(lag, n - 1) + 1):
        w = 1.0 - lag_i / (lag + 1.0)
        cov = float((u[lag_i:] * u[:-lag_i]).sum() / n)
        s2 += 2.0 * w * cov
    if s2 <= 0:
        return 0.0 if mean == 0 else float("inf")
    return float(mean / np.sqrt(s2 / n))


def split_half_sign(led, split=SPLIT):
    """Sign of strategy return on each side of the frozen split date
    (2021-01-01 per registry exact_rules.split_half)."""
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    cut = pd.Timestamp(split)
    h1 = eq[eq.index < cut]
    h2 = eq[eq.index >= cut]
    if len(h1) < 2 or len(h2) < 2:
        return None
    s1 = float(h1.iloc[-1] / h1.iloc[0] - 1)
    s2 = float(h2.iloc[-1] / h2.iloc[0] - 1)
    return {"split_date": str(cut.date()),
            "h1_ret_pct": round(s1 * 100, 2),
            "h2_ret_pct": round(s2 * 100, 2),
            "same_sign": bool(np.sign(s1) == np.sign(s2))}


def dsr_block(led, n_trials):
    """Deflated Sharpe of the strategy's own daily returns vs
    trials.cumulative at scoring time (registry multiple_testing.rule).
    n_trials = cumulative + this run's cell ordinal (each scored cell
    increments the counter before the next is evaluated)."""
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    dr = eq.pct_change().dropna()
    if len(dr) < 30 or not dr.std():
        return None
    sr_ann = float(dr.mean() / dr.std() * math.sqrt(252))
    res = ds.deflated_sharpe(sr_ann / math.sqrt(252), len(dr), n_trials,
                             skew=float(dr.skew()),
                             kurt=float(dr.kurt()) + 3.0)
    return {"n_trials": n_trials,
            "sr_ann": round(sr_ann, 4),
            "dsr": round(res["dsr"], 4),
            "clears_5pct": bool(res["clears_5pct"]),
            "e_max_sr_period": round(res["e_max_sr_period"], 6)}


def enrich_metrics(led, bench_eq_series, metrics):
    """Add family-contract stats to an equity_metrics block."""
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    strat_dr = eq.pct_change().dropna()
    bench_dr = bench_eq_series.reindex(eq.index).ffill().pct_change().dropna()
    active = (strat_dr - bench_dr.reindex(strat_dr.index)).dropna()
    metrics["nw_t_active_lag5"] = (None if not len(active)
                                 else round(newey_west_t(active.values), 2))
    metrics["split_half"] = split_half_sign(led)
    return metrics


# ---------------------------------------------------------------------------
# equity funnel + basket (frozen stages 1-4)
# ---------------------------------------------------------------------------

def load_funnel_panels(data_dir):
    """Build the funnel panels once: TR close, raw close, turnover
    median L, ATR ratio, liveness. Returns dict of DataFrames on the
    set100.csv benchmark calendar."""
    data_dir = Path(data_dir)
    bench = pd.read_csv(data_dir / BENCH_CAL, parse_dates=["date"])
    cal = bench.set_index("date")["close"].astype(float).sort_index().index
    tr_px, raw_px, tv, atr_ratio = {}, {}, {}, {}
    tdir = data_dir / "set_pit_stocks_tr"
    rdir = data_dir / "set_pit_stocks"
    for f in sorted(tdir.glob("*.csv")):
        t = f.stem
        if t in sw.IDX:
            continue
        tr = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        if "tr_close" not in tr.columns:
            raise ValueError(f"{f}: missing tr_close — rebuild "
                             "build_total_return.py")
        raw_f = rdir / f.name
        if not raw_f.exists():
            continue
        raw = pd.read_csv(raw_f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        tr_px[t] = tr["tr_close"].astype(float)
        raw_close = raw["close"].astype(float)
        raw_px[t] = raw_close
        tv[t] = (raw_close * raw["volume"].astype(float)) \
            .replace([np.inf, -np.inf], np.nan).dropna()
        h, l, c = (raw["high"].astype(float), raw["low"].astype(float),
                   raw_close)
        pc = c.shift(1)
        trng = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()],
                         axis=1).max(axis=1)
        atr_ratio[t] = (trng.rolling(ATR_N).mean() / c) \
            .replace([np.inf, -np.inf], np.nan)
    P = pd.DataFrame(tr_px).sort_index().reindex(
        cal, method="ffill").ffill(limit=sw.MISSING_CLOSE_CARRY_LIMIT)
    raw_close = pd.DataFrame(raw_px).sort_index().reindex(cal)
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(TURNOVER_WIN, min_periods=TURNOVER_MIN).median()
    L = L.reindex(cal, method="ffill").reindex(columns=P.columns)
    atr_ratio = pd.DataFrame(atr_ratio).sort_index().reindex(
        cal, method="ffill").ffill(limit=sw.MISSING_CLOSE_CARRY_LIMIT)
    sma200 = P.rolling(SMA_N).mean()
    first_raw = {t: raw_close[t].first_valid_index()
                 for t in raw_close.columns}
    # liveness: last raw date <= d within LIVE_DAYS calendar days.
    # A stock with no raw row yet has last_raw=NaT -> not live, which
    # also covers the first_raw<=d condition for free.
    last_raw = pd.DataFrame(
        {t: pd.Series(raw_close[t].dropna().index,
                      index=raw_close[t].dropna().index)
         for t in raw_close.columns}).reindex(cal, method="ffill")
    cal_s = pd.Series(cal, index=cal)
    live = pd.DataFrame(
        {t: ((cal_s - last_raw[t]).dt.days <= LIVE_DAYS).fillna(False)
         for t in raw_close.columns})
    return {"cal": cal, "P": P, "raw_close": raw_close, "L": L,
            "atr_ratio": atr_ratio, "sma200": sma200, "live": live,
            "first_raw": first_raw}


def month_ends(cal):
    """Last TRADING day of each month (resample values, not the
    month-end calendar labels — those are often weekends/holidays not
    in cal)."""
    s = pd.Series(cal, index=cal)
    return list(pd.DatetimeIndex(
        s.resample("ME").last().dropna().values))


def compute_cohorts(pan, fraction):
    """Frozen funnel stages 1-3 -> {month_end: [tickers]}.

    At each month-end m: eligible = live(m) & first_raw<=m;
    turnover rank top `fraction`; trend filter tr_close>SMA200 &
    atr_ratio>=ATR_FLOOR. Cohort becomes effective the next trading
    day (handled by caller via effective_from mapping)."""
    P, L, live = pan["P"], pan["L"], pan["live"]
    sma, atr = pan["sma200"], pan["atr_ratio"]
    out = {}
    for m in month_ends(pan["cal"]):
        if m not in L.index:
            continue
        elig = live.loc[m]
        elig = elig[elig].index
        if not len(elig):
            out[m] = []
            continue
        tov = L.loc[m, elig].dropna()
        if not len(tov):
            out[m] = []
            continue
        cutoff = tov.quantile(1.0 - fraction)
        top = tov[tov >= cutoff].index
        px, sm, at = P.loc[m, top], sma.loc[m, top], atr.loc[m, top]
        ok = (px > sm) & (at >= ATR_FLOOR)
        out[m] = sorted(ok[ok].index.tolist())
    return out


def build_basket_index(pan, cohorts):
    """Basket TR index B (close-only) + per-day active-cohort id.

    B_ret(d) = mean of cohort member tr_close returns on d (NaN->0 per
    missing-close policy; empty cohort -> 0). Cohort for day d's return
    = cohort of latest month-end strictly < d."""
    cal = pan["cal"]
    R = pan["P"].pct_change().fillna(0.0)
    mes = sorted(cohorts.keys())
    Rsub = R  # full panel; cohort slicing per day
    bret = pd.Series(0.0, index=cal)
    cohort_id = pd.Series(-1, index=cal, dtype=int)
    mes_idx = {m: i for i, m in enumerate(mes)}
    # map each day to cohort ordinal (latest me < d)
    mes_arr = np.array(mes)
    day_pos = np.searchsorted(mes_arr, cal.values, side="left") - 1
    valid = day_pos >= 0
    ordered_cohorts = [cohorts[m] for m in mes]
    tick_pos = {t: j for j, t in enumerate(R.columns)}
    Rv = R.values
    cal_v = cal.values
    for di in np.nonzero(valid)[0]:
        ci = day_pos[di]
        members = ordered_cohorts[ci]
        cohort_id.iloc[di] = ci
        if not members:
            continue
        cols = [tick_pos[t] for t in members if t in tick_pos]
        if cols:
            bret.iloc[di] = float(np.nanmean(Rv[di, cols]))
    B = (1.0 + bret).cumprod()
    return B, cohort_id, R, mes


def run_basket(pan, cohorts, B, signal_pos, start, end):
    """Basket position sim: EW cohort weights with drift, signal from
    B's close series, costs on flips + monthly cohort turnover."""
    cal = pan["cal"]
    R = pan["P"].pct_change().fillna(0.0)
    mes = sorted(cohorts.keys())
    mes_arr = np.array(mes)
    tickers = list(R.columns)
    tidx = {t: i for i, t in enumerate(tickers)}
    Rv = R.values
    # cohort ordinal effective for each day's RETURN (latest me < d)
    ret_ci = np.searchsorted(mes_arr, cal.values, side="left") - 1
    # target cohort at close of day i = cohort earning on day i+1
    ordered = [cohorts[m] for m in mes]
    w = np.zeros(len(tickers))
    eq = 1.0
    cur = 0
    rows = []
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end or cal[-1])
    sig = signal_pos.reindex(cal).fillna(0).astype(int)
    bench = pan.get("bench_close")
    b0 = float(bench.iloc[0]) if bench is not None else None
    nhold = 0
    for i, d in enumerate(cal):
        if d < start_ts:
            # still need weight drift? positions only exist in-window;
            # pre-start days are flat by convention (state resets).
            continue
        if d > end_ts:
            break
        # earn today's return with weights set at prev close
        r = Rv[i]
        port = float((w * r).sum())
        eq *= 1.0 + port
        # drift weights through today's returns
        if port != -1.0:
            w = w * (1.0 + r) / (1.0 + port)
            w[np.abs(w) < 1e-12] = 0.0
        # close-of-day target: signal decides, cohort = day i+1's
        want = int(sig.iloc[i]) if i < len(sig) else 0
        tgt = np.zeros(len(tickers))
        if want == 1:
            ci = ret_ci[i + 1] if i + 1 < len(cal) else ret_ci[i]
            if 0 <= ci < len(ordered) and ordered[ci]:
                members = [tidx[t] for t in ordered[ci] if t in tidx]
                if members:
                    tgt[members] = 1.0 / len(members)
        dw = tgt - w
        turnover = float(np.abs(dw).sum())
        if turnover > 0:
            eq *= 1.0 - COST * turnover
        action = ""
        if want != cur:
            action = "BUY" if want == 1 else "SELL"
        elif turnover > 1e-9:
            action = "REBAL"
        w = tgt
        cur = want
        nhold = int((w > 0).sum())
        rows.append({"date": str(d.date()), "eq": round(eq, 6),
                     "bench_eq": round(float(bench.loc[d] / b0), 6)
                     if bench is not None and d in bench.index else None,
                     "n_hold": nhold if cur else 0,
                     "pos": cur, "action": action,
                     "px": round(float(B.iloc[i]), 4),
                     "holdings": ",".join(tickers[j] for j in
                                          np.nonzero(w > 0)[0])[:240]})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# scoring driver
# ---------------------------------------------------------------------------

def cell_id(family, expr, params):
    return f"{family}/{expr}/{params}"


def score_expression_single(data_dir, expr, pos, start, end):
    """Index-leg scoring: signals on the index OHLC, ledger vs own B&H."""
    csv_name = INDEX_CSV[expr]
    df = load_index(data_dir, csv_name)
    bench = df["close"]
    pos = pos.reindex(df.index).fillna(0).astype(int)
    led = run_single(df["close"], bench, pos, start, end)
    return led, df


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-thb-usd-causality data dir")
    ap.add_argument("--out", default=None,
                    help="report output dir (scorecards + ledgers)")
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=None)
    ap.add_argument("--funnel", choices=["quintile", "decile"],
                    default="quintile",
                    help="canonical quintile; decile = declared "
                         "sensitivity (+1 trials per scored cell)")
    ap.add_argument("--index-history", choices=["common", "full"],
                    default="common",
                    help="common = 2016-01-04 window (canonical); "
                         "full = from first signal-able date "
                         "(declared sensitivity, +1 trials per cell)")
    ap.add_argument("--selftest", action="store_true",
                    help="mechanics-only check: panels, cohorts, "
                         "signal counts — NO performance metrics")
    a = ap.parse_args()
    data_dir = Path(a.data)
    fraction = 0.20 if a.funnel == "quintile" else 0.10
    start = a.start if a.index_history == "common" else None
    if a.index_history == "full":
        # first date where N=120 warmup is satisfiable per series is
        # handled inside each leg; use earliest index start
        start = "1990-01-01"

    # ---- panels -----------------------------------------------------------
    pan = load_funnel_panels(data_dir)
    # The declared forward holdout (2026-12-19 -> 2027-06-30) is reserved
    # for paper accumulation — the scored window is capped at the last
    # trading day BEFORE it so backtest evidence can never contaminate
    # the holdout, no matter how far "data end" runs.
    cap = (pd.Timestamp(HOLDOUT_START) - pd.Timedelta(days=1)).date()
    data_end = min(pan["cal"][-1].date(), cap)
    end = min(pd.Timestamp(a.end).date() if a.end else data_end, cap)
    end = str(end)
    cohorts = compute_cohorts(pan, fraction)
    B, cohort_id, R, mes = build_basket_index(pan, cohorts)
    basket_close = pd.DataFrame({"close": B})
    pan["bench_close"] = pd.read_csv(data_dir / BENCH_CAL,
                                     parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()

    # basket ATR for atr-trail exit on the close-only index
    B_atr = atr14(basket_close)

    if a.selftest:
        selftest(pan, cohorts, B, mes, data_dir, basket_close, B_atr)
        return

    # ---- canonical grid ----------------------------------------------------
    results = []
    ledgers = {}
    # trials baseline: cumulative BEFORE this run; each scored cell
    # occupies the next ordinal (registry counter_rule).
    reg = json.loads((ROOT / "strategy-registry.json").read_text())
    base_trials = int(reg["multiple_testing"]["trials"]
                      ["cumulative_scored_variants"])
    # index legs
    for expr in INDEX_CSV:
        df = load_index(data_dir, INDEX_CSV[expr])
        atr = atr14(df)
        for n in T1_N:
            for ex in T1_EXITS:
                m = T1_EXIT_M.get(ex)
                pos, trades = donchian_position(
                    df["close"], n, ex, m=m, atr=atr, start=start)
                led, _ = score_expression_single(
                    data_dir, expr, pos, start, end)
                sid = cell_id("trend-donchian", expr,
                              f"n{n}-{ex}")
                ledgers[sid] = led
                results.append((sid, led, df["close"],
                                sum(1 for t in trades
                                    if t["side"] == "BUY")))
        for L in T2_L:
            pos, trades = regchannel_position(df["close"], L, start=start)
            led, _ = score_expression_single(
                data_dir, expr, pos, start, end)
            sid = cell_id("trend-regression-channel", expr, f"L{L}")
            ledgers[sid] = led
            results.append((sid, led, df["close"],
                            sum(1 for t in trades
                                if t["side"] == "BUY")))
    # basket leg (shared by both families)
    for n in T1_N:
        for ex in T1_EXITS:
            m = T1_EXIT_M.get(ex)
            pos, trades = donchian_position(
                basket_close["close"], n, ex, m=m, atr=B_atr,
                start=start)
            led = run_basket(pan, cohorts, B, pos, start, end)
            sid = cell_id("trend-donchian", "basket-ew",
                          f"n{n}-{ex}")
            ledgers[sid] = led
            results.append((sid, led, pan["bench_close"],
                            sum(1 for t in trades
                                if t["side"] == "BUY")))
    for L in T2_L:
        pos, trades = regchannel_position(basket_close["close"], L,
                                          start=start)
        led = run_basket(pan, cohorts, B, pos, start, end)
        sid = cell_id("trend-regression-channel", "basket-ew", f"L{L}")
        ledgers[sid] = led
        results.append((sid, led, pan["bench_close"],
                        sum(1 for t in trades if t["side"] == "BUY")))

    # ---- scorecards --------------------------------------------------------
    outdir = Path(a.out) if a.out else None
    cards = []
    for i, (sid, led, bench_close, n_entries) in enumerate(results):
        if led.empty:
            continue
        metrics = sw.equity_metrics(led, 1.0)
        bser = pd.Series(led["bench_eq"].astype(float).values,
                         index=pd.to_datetime(led["date"]))
        metrics = enrich_metrics(led, bser, metrics)
        metrics["n_signal_entries"] = n_entries
        metrics["dsr"] = dsr_block(led, base_trials + i + 1)
        metrics["cost_model"] = ("0.15%/side per |dw| on flips; basket "
                                 "legs add monthly cohort turnover")
        wend = str(pd.to_datetime(led["date"]).iloc[-1].date())
        # window is hard-capped at HOLDOUT_START-1, so it always ends
        # before registration -> verified per scorecard-schema rule;
        # the declared holdout stays reserved for forward paper.
        verified = wend < REGISTERED
        vreasons = [f"evaluation window ends {wend}, before registry "
                    f"registration {REGISTERED}",
                    f"scored window capped at {cap}; forward holdout "
                    f"{HOLDOUT_START} -> {HOLDOUT_END} reserved for "
                    "paper accumulation"]
        cards.append({
            "id": sid,
            "name": sid,
            "wave": 2,
            "horizon": "H2-weeks-to-H3-months",
            "status": "scored-phase1",
            "registered": REGISTERED,
            "holdout_start": HOLDOUT_START,
            "holdout_end": HOLDOUT_END,
            "definition_hash": "see strategy-registry.json entry",
            "evidence": metrics,
            "verdict": {"state": "incubate",
                        "reasons": ["phase-1 discovery score — "
                                    "verdict belongs to the wave-2 "
                                    "tournament + forward paper"],
                        "caveats": ["insample-only until forward "
                                    "paper holdout accrues",
                                    "index legs are price-return "
                                    "series (no TR index exists)"]},
            "verification": {
                "state": "verified" if verified else "insample-only",
                "reasons": vreasons,
            },
        })
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "trendline-scorecards.json").write_text(
            json.dumps({"schema_version":
                        "trading-strategy-scorecard/v1",
                        "generated_at": str(pd.Timestamp.now()),
                        "data": {"path": str(data_dir),
                                 "end": str(pan["cal"][-1].date())},
                        "strategies": cards}, indent=1))
        for sid, led in ledgers.items():
            led.to_csv(outdir / f"ledger_{sid.replace('/', '_')}.csv",
                       index=False)
        md = ["# Trendline family scorecards (phase 1)\n"]
        for c in cards:
            ev = c["evidence"]
            md.append(
                f"- `{c['id']}`: {ev.get('total_ret_pct')}% "
                f"CAGR {ev.get('cagr_pct')}% Sharpe "
                f"{ev.get('sharpe')} maxDD {ev.get('maxdd_pct')}% "
                f"vs bench {ev['benchmark']['total_ret_pct']}% "
                f"NWt {ev.get('nw_t_active_lag5')}")
        (outdir / "trendline-scorecards.md").write_text("\n".join(md))
    print(json.dumps({"scored": len(cards),
                      "out": str(outdir) if outdir else None}, indent=1))


def selftest(pan, cohorts, B, mes, data_dir, basket_close, B_atr):
    """Mechanics-only validation — NO returns/PnL computed."""
    sizes = [len(v) for v in cohorts.values() if v]
    print(json.dumps({
        "panels": {"tickers": int(pan["P"].shape[1]),
                   "cal_days": int(len(pan["cal"])),
                   "cal_range": [str(pan["cal"][0].date()),
                                 str(pan["cal"][-1].date())]},
        "cohorts": {"month_ends": len(mes),
                    "nonempty": int(sum(1 for v in cohorts.values()
                                        if v)),
                    "size_min": min(sizes) if sizes else None,
                    "size_med": float(np.median(sizes)) if sizes else None,
                    "size_max": max(sizes) if sizes else None,
                    "last3": {str(m.date()): len(cohorts[m])
                              for m in mes[-3:]}},
        "basket_index": {"first": str(B.dropna().index[0].date()),
                         "last": str(B.index[-1].date()),
                         "nan": int(B.isna().sum())},
    }, indent=1))
    # signal mechanics on one index + basket (counts only, no equity)
    checks = []
    for expr, csv_name in INDEX_CSV.items():
        df = load_index(data_dir, csv_name)
        atr = atr14(df)
        for n in T1_N[:1]:
            pos, trades = donchian_position(df["close"], n,
                                            "donchian-low-20", m=20,
                                            atr=atr)
            checks.append({"cell": f"donchian/{expr}/n{n}-low20",
                           "entries": sum(1 for t in trades
                                          if t["side"] == "BUY"),
                           "exits": sum(1 for t in trades
                                        if t["side"] == "SELL"),
                           "final_pos": int(pos.iloc[-1])})
        pos2, tr2 = regchannel_position(df["close"], T2_L[0])
        checks.append({"cell": f"regchannel/{expr}/L{T2_L[0]}",
                       "entries": sum(1 for t in tr2
                                      if t["side"] == "BUY"),
                       "exits": sum(1 for t in tr2
                                    if t["side"] == "SELL"),
                       "final_pos": int(pos2.iloc[-1])})
    pos, trades = donchian_position(basket_close["close"], 55,
                                    "donchian-low-20", m=20, atr=B_atr)
    checks.append({"cell": "donchian/basket-ew/n55-low20",
                   "entries": sum(1 for t in trades
                                  if t["side"] == "BUY"),
                   "exits": sum(1 for t in trades
                                if t["side"] == "SELL"),
                   "final_pos": int(pos.iloc[-1])})
    pos2, tr2 = regchannel_position(basket_close["close"], T2_L[0])
    checks.append({"cell": f"regchannel/basket-ew/L{T2_L[0]}",
                   "entries": sum(1 for t in tr2 if t["side"] == "BUY"),
                   "exits": sum(1 for t in tr2 if t["side"] == "SELL"),
                   "final_pos": int(pos2.iloc[-1])})
    print(json.dumps({"signal_mechanics": checks}, indent=1))


if __name__ == "__main__":
    main()
