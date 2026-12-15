#!/usr/bin/env python3
"""Mean-Reversion God evaluation — card god-mean-reversion.

Standard contract: PIT universe (set_pit_stocks + members_on gates +
45d liveness), ~30bp round-trip cost reported net-of-cost, basket-Oracle
capture via the existing oracle_replay machinery, holdout/verification
discipline per scorecard-schema.json.

Strategy under test (card spec, verbatim rules):
  z = (close - rolling_mean) / rolling_std, window = 2x estimated OU
  half-life (per series, clipped to [10, 126] trading days)
  enter |z| > 2 fade, exit |z| < 0.5, hard stop |z| > 3.5
  entry zone restricted to 2 < |z| <= 3.5 (a name already beyond the
  stop is not faded — documented deviation guard, not a fitted param)

Required components:
  * ADF test per series before trusting (deviation series AND log-price
    level; level expected to fail — reported honestly)
  * OU half-life via OLS Delta-y on y_lag (kappa = -slope; kappa <= 0
    means no reversion -> series excluded from trading)
  * rolling Hurst regime gate (minimal R/S on log-price, trailing 126d,
    evaluated lazily at candidate signal days; trade only when H < 0.45)
  * volume-climax overlay (does extreme-volume z-extremes revert more?)
  * basket-Oracle capture via oracle_replay.window_episode on per-
    episode pseudo-price curves (exact for longs; mirror transform
    2 - P/Pe for shorts keeps endpoint returns exact)

Universe variants scored:
  mr-z-sym        symmetric fade (long z<-2, short z>+2), no Hurst gate
  mr-z-sym-h      symmetric + Hurst<0.45 gate
  mr-z-long       long-only dip fade (feasible SET variant), no gate
  mr-z-long-h     long-only + Hurst gate
  mr-z-sym-w63    symmetric, fixed 63d window (HL-lookahead robustness)

Sensitivity: USD/THB and XAU daily z-fade, same rules, single instrument.

Runs on tony-dell where the gitignored data lives:
  PYTHONPATH=<exec>/experiments/trading-strategy-eval \
    <venv>/python mean_reversion_eval.py --data <gold data dir> --out <out>
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

COST_SIDE = 0.0015          # registry convention: 0.15%/side ~ 30bp RT
MAX_POS = 10                # house TOPN convention
FRAC = 0.10                 # notional per position = 10% of equity at entry
ENTER_Z, EXIT_Z, STOP_Z = 2.0, 0.5, 3.5
DEV_WIN = 63                # deviation window for OU/ADF estimation
HL_MIN_D, HL_MAX_D = 5.0, 500.0
W_MIN, W_MAX = 10, 126      # z window = clip(2*HL)
W63 = 63                     # fixed-window robustness variant
HURST_WIN = 126
HURST_MAX = 0.45
LIVE_DAYS = 45
IDX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def r2(x, nd=2):
    if x is None:
        return None
    try:
        if pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


# ---------------------------------------------------------------- stats

def hurst_rs(x):
    """Rescaled-range Hurst exponent (classic R/S) for 1-D array x.

    Slope of log(mean R/S) vs log(subseries length). Minimal
    implementation for the regime gate; biased at small n, used only
    as a coarse H<0.45 filter, not a precise estimate.
    """
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 48 or np.nanstd(x) == 0:
        return np.nan
    # tau grid: ~10 points from 8 to n//2
    taus = np.unique(np.linspace(8, max(9, n // 2), 10).astype(int))
    logs_t, logs_rs = [], []
    for tau in taus:
        if tau < 8:
            continue
        nch = n // tau
        if nch < 1:
            continue
        rs_vals = []
        for c in range(nch):
            seg = x[c * tau:(c + 1) * tau]
            sd = seg.std()
            if sd == 0 or not np.isfinite(sd):
                continue
            dev = np.cumsum(seg - seg.mean())
            rs_vals.append((dev.max() - dev.min()) / sd)
        if not rs_vals:
            continue
        rs = float(np.mean(rs_vals))
        if rs > 0 and np.isfinite(rs):
            logs_t.append(np.log(tau))
            logs_rs.append(np.log(rs))
    if len(logs_t) < 4:
        return np.nan
    return float(np.polyfit(logs_t, logs_rs, 1)[0])


def series_stats(close, volume):
    """Per-series OU/ADF diagnostics on the deviation series.

    y = log(close) - MA63(log(close)); OU: dy_t = a + b*y_{t-1},
    kappa = -b, HL = ln2/kappa trading days. ADF on y (deviation,
    the trust gate) and on log-price level (expected to fail).
    """
    out = {"n_obs": int(len(close))}
    close = close.astype(float)
    close = close[close > 0]
    if len(close) < 130:
        out.update(kappa=np.nan, hl_days=np.nan, trusted=False)
        return out
    logp = np.log(close)
    y = logp - logp.rolling(DEV_WIN).mean()
    dy = y.diff()
    yl = y.shift(1)
    m = (yl.notna() & dy.notna()).values
    if m.sum() < 100:
        out.update(kappa=np.nan, hl_days=np.nan, trusted=False)
        return out
    xv = yl.values[m]
    yv = dy.values[m]
    X = np.column_stack([np.ones(m.sum()), xv])
    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
    kappa = float(-beta[1])
    hl = float(np.log(2) / kappa) if kappa > 0 else np.nan
    out.update(kappa=r2(kappa, 5), hl_days=r2(hl, 1) if np.isfinite(hl) else None)
    # ADF — statsmodels if available, else skip with flag
    try:
        from statsmodels.tsa.stattools import adfuller
        yd = y.dropna()
        if len(yd) >= 100:
            res = adfuller(yd.values, regression="c", autolag="AIC")
            out["adf_dev_stat"] = r2(res[0], 3)
            out["adf_dev_p"] = r2(res[1], 4)
            out["adf_dev_pass5"] = bool(res[1] < 0.05)
        lp = logp.dropna()
        if len(lp) >= 100:
            res2 = adfuller(lp.values, regression="c", autolag="AIC")
            out["adf_px_stat"] = r2(res2[0], 3)
            out["adf_px_p"] = r2(res2[1], 4)
            out["adf_px_pass5"] = bool(res2[1] < 0.05)
    except Exception as e:  # noqa: BLE001
        out["adf_error"] = str(e)[:120]
    out["trusted"] = bool(
        np.isfinite(kappa) and kappa > 0 and np.isfinite(hl)
        and HL_MIN_D <= hl <= HL_MAX_D
        and out.get("adf_dev_pass5", False))
    if out["trusted"]:
        w = int(round(2 * hl))
        out["z_window"] = int(min(max(w, W_MIN), W_MAX))
    return out


def _stats_worker(path):
    try:
        df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        st = series_stats(df["close"], df["volume"] if "volume" in df else None)
        st["ticker"] = Path(path).stem
        return st
    except Exception as e:  # noqa: BLE001
        return {"ticker": Path(path).stem, "error": str(e)[:160]}


# ---------------------------------------------------------------- panels

def load_csv_series(data_dir, name):
    df = pd.read_csv(Path(data_dir) / name, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return df


def build_stock_panels(data_dir, stocks_sub, bench_csv, limit_tickers=None,
                       jobs=1, pregenerated_stats=None):
    """Return dict of per-ticker arrays aligned to the benchmark calendar.

    Panels (all indexed by bench trading days):
      R   raw close, NaN when the ticker has no print that day
      P   bounded-ffill close (MISSING_CLOSE_CARRY_LIMIT rows) for marks
      V   raw volume (NaN when absent)
      Z   z-score with per-series window = clip(2*HL, 10, 126), trusted
          series only (computed on the ticker's own calendar, carried
          <=3 bench days for minor calendar mismatches)
      Z63 same with fixed 63d window (robustness variant)
      VR  volume / 63d rolling median (own calendar), carried <=3d
      MM  member mask, LM live mask (<=45d since last print),
          FM fresh-print mask (= R notna)
    """
    data_dir = Path(data_dir)
    files = sorted((data_dir / stocks_sub).glob("*.csv"))
    if limit_tickers:
        files = files[:limit_tickers]
    bench_df = load_csv_series(data_dir, bench_csv)
    cal = bench_df.index
    n = len(cal)
    carry = 60

    # membership: mark bench days inside each PIT interval
    member_masks = {}
    pit_path = data_dir / "set_constituents_pit.csv"
    if pit_path.exists():
        pit = pd.read_csv(pit_path)
        pit = pit[pit["index"] == "SET100"]
        # vectorized per interval via searchsorted on both bounds
        vf = pd.to_datetime(pit["valid_from"]).values
        vt = pd.to_datetime(pit["valid_to"]).values
        starts = np.searchsorted(cal.values, vf, side="left")
        ends = np.searchsorted(cal.values, vt, side="right")
        for sym, s, e in zip(pit["symbol"], starts, ends):
            if e > s:
                member_masks.setdefault(sym, np.zeros(n, dtype=bool))
                member_masks[sym][s:e] = True

    panels = {k: {} for k in
              ("R", "P", "V", "Z", "Z63", "VR", "MM", "LM", "FM")}
    # Phase A: per-series OU/ADF diagnostics in a process pool — the
    # adfuller autolag search dominates runtime on ~3000-obs series.
    stats_rows = []
    stats_by_ticker = {}
    stat_files = [f for f in files if f.stem not in IDX_TICKERS]
    if pregenerated_stats is not None:
        stats_rows = pregenerated_stats
        stats_by_ticker = {st.get("ticker"): st for st in stats_rows}
    elif jobs and jobs > 1 and len(stat_files) > 4:
        import multiprocessing as mp
        with mp.Pool(processes=min(jobs, len(stat_files))) as pool:
            for st in pool.imap_unordered(
                    _stats_worker, [str(f) for f in stat_files]):
                stats_rows.append(st)
                stats_by_ticker[st.get("ticker")] = st
    else:
        for f in stat_files:
            st = _stats_worker(str(f))
            stats_rows.append(st)
            stats_by_ticker[st.get("ticker")] = st

    tickers = []
    for f in files:
        t = f.stem
        if t in IDX_TICKERS:
            continue
        st = stats_by_ticker.get(t)
        if st is None or st.get("error"):
            continue
        try:
            df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        except Exception:  # noqa: BLE001
            continue
        if len(df) < 130:
            continue
        tickers.append(t)
        close = df["close"].astype(float)
        vol = df["volume"].astype(float) if "volume" in df else None

        r = close.reindex(cal)                       # raw, NaN absent
        p = r.ffill(limit=carry)                     # bounded carry marks
        panels["R"][t] = r.values.astype(float)
        panels["P"][t] = p.values.astype(float)
        if vol is not None:
            panels["V"][t] = vol.reindex(cal).values.astype(float)
        else:
            panels["V"][t] = np.full(n, np.nan)

        # z on own calendar with per-series window; BOTH z panels are
        # gated by the trust precondition (ADF pass + kappa>0 + sane HL)
        trusted = bool(st.get("trusted"))
        w = int(st.get("z_window") or W63)
        for key, win in (("Z", w if trusted else None),
                         ("Z63", W63 if trusted else None)):
            if win is None:
                panels[key][t] = np.full(n, np.nan)
                continue
            ma = close.rolling(win).mean()
            sd = close.rolling(win).std()
            z = ((close - ma) / sd).replace([np.inf, -np.inf], np.nan)
            zr = z.reindex(cal, method="ffill", limit=3)
            panels[key][t] = zr.values.astype(float)

        # volume ratio on own calendar
        if vol is not None and vol.notna().sum() >= 63:
            vmed = vol.rolling(63, min_periods=20).median()
            vr = (vol / vmed).replace([np.inf, -np.inf], np.nan)
            panels["VR"][t] = vr.reindex(cal, method="ffill",
                                       limit=3).values.astype(float)
        else:
            panels["VR"][t] = np.full(n, np.nan)

        panels["MM"][t] = member_masks.get(t, np.zeros(n, bool))
        rr = panels["R"][t]
        panels["FM"][t] = np.isfinite(rr)
        # live mask: <=45 calendar days since last finite R
        last_dt = pd.Series(cal).where(pd.Series(rr).notna()).ffill()
        # last_dt holds Timestamps; compute days since via numpy
        ld = last_dt.values.astype("datetime64[ns]")
        days_since = (cal.values - ld) / np.timedelta64(1, "D")
        days_since = np.where(np.isfinite(days_since.astype(float)),
                              days_since.astype(float), np.inf)
        panels["LM"][t] = days_since <= LIVE_DAYS

    bench = bench_df["close"].astype(float)
    return {"cal": cal, "bench": bench, "panels": panels,
            "stats": stats_rows, "tickers": tickers}


# ---------------------------------------------------------------- sim

def build_candidates(bundle, zkey, thresh=1.0):
    """Precompute per-bench-day (ticker, z) signal candidates for one
    z panel — only finite |z| > thresh rows, so the daily sim loop
    touches a handful of names instead of the full panel."""
    Z = bundle["panels"][zkey]
    tickers = bundle["tickers"]
    Zm = np.column_stack([Z[t] for t in tickers])
    mask = np.isfinite(Zm) & (np.abs(Zm) > thresh)
    rows, cols = np.where(mask)
    out = {}
    for r, c in zip(rows.tolist(), cols.tolist()):
        out.setdefault(r, []).append((tickers[c], float(Zm[r, c])))
    return out


def simulate(bundle, variant, cand_by_day, start=None):
    """Daily z-fade portfolio sim.

    variant keys: long_only, hurst_gate, zkey ('Z' or 'Z63')
    cand_by_day: {bench_idx: [(ticker, z), ...]} from build_candidates
    Returns (ledger_df, episodes_list, diag dict).
    """
    cal = bundle["cal"]
    bench = bundle["bench"]
    P = bundle["panels"]
    start_ts = pd.Timestamp(start) if start else cal[0]
    i0 = int(np.searchsorted(cal.values, np.datetime64(start_ts)))
    long_only = variant.get("long_only", False)
    hgate = variant.get("hurst_gate", False)
    zkey = variant.get("zkey", "Z")

    positions = {}   # ticker -> dict
    episodes = []
    rows = []
    eq = 1.0
    bench0 = float(bench.iloc[i0])
    prev_i = i0 - 1
    n_blocked_hurst = 0
    n_blocked_trust = 0
    n_signals = 0
    turnover_today = 0.0

    # Precompute numpy views
    R, Pp, Z, VR = P["R"], P["P"], P[zkey], P["VR"]
    MM, LM, FM = P["MM"], P["LM"], P["FM"]

    for i in range(i0, len(cal)):
        d = cal[i]
        turnover_today = 0.0
        # 1) mark P&L of positions carried from previous day
        if prev_i >= 0:
            pnl = 0.0
            for t, pos in positions.items():
                p_prev = Pp[t][prev_i]
                p_cur = Pp[t][i]
                if not (np.isfinite(p_prev) and np.isfinite(p_cur)) \
                        or p_prev <= 0:
                    continue
                dp = p_cur - p_prev
                pnl += pos["dir"] * pos["qty"] * dp
            eq += pnl
        # 2) exits at close i (z evaluated on fresh prints only)
        exited = []
        for t, pos in positions.items():
            reason = None
            eligible = bool(MM[t][i] and LM[t][i])
            if not eligible:
                reason = "eligibility"
            elif FM[t][i] and np.isfinite(Z[t][i]):
                z = float(Z[t][i])
                if abs(z) < EXIT_Z:
                    reason = "target"
                elif abs(z) > STOP_Z:
                    reason = "stop"
            if reason:
                exited.append((t, pos, reason))
        for t, pos, reason in exited:
            px_raw = Pp[t][i]
            px = px_raw if np.isfinite(px_raw) and px_raw > 0 \
                else pos["last_px"]
            qty = pos["qty"]
            notional = qty * (px if np.isfinite(px) and px > 0
                              else pos["last_px"])
            cost = COST_SIDE * abs(notional)
            eq -= cost
            gross = pos["dir"] * (px / pos["entry_px"] - 1) \
                if np.isfinite(px) and px > 0 else 0.0
            if reason == "eligibility" and not np.isfinite(px_raw):
                ep_exit_px = ""
            else:
                ep_exit_px = px
            ep = {
                "episode_id": f"{variant['name']}-{t}-{len(episodes):05d}",
                "variant": variant["name"], "ticker": t, "side":
                pos["dir"], "entry_date": str(pos["entry_date"].date()),
                "exit_date": str(d.date()), "entry_px": pos["entry_px"],
                "exit_px": ep_exit_px,
                "gross_ret_pct": r2(gross * 100, 4),
                "net_ret_pct": r2(((1 + gross) * (1 - COST_SIDE) ** 2
                                   - 1) * 100, 4),
                "holding_days": int(i - pos["entry_i"]),
                "z_entry": r2(pos["z_entry"], 3),
                "z_exit": r2(float(Z[t][i]), 3)
                if np.isfinite(Z[t][i]) else None,
                "vol_ratio_entry": r2(pos["vol_ratio"], 3),
                "hurst_entry": r2(pos["hurst"], 3),
                "exit_reason": reason,
                "entry_i": pos["entry_i"], "exit_i": i,
            }
            episodes.append(ep)
            del positions[t]
            turnover_today += abs(notional) / max(eq, 1e-9)
        # 3) entries at close i
        cands = []
        for t, z in cand_by_day.get(i, ()):
            if t in positions:
                continue
            if not (MM[t][i] and LM[t][i] and FM[t][i]):
                continue
            az = abs(z)
            if not (ENTER_Z < az <= STOP_Z):
                continue
            direction = -1 if z > 0 else 1
            if long_only and direction < 0:
                n_blocked_trust += 1   # long-only skips shorts (counted)
                continue
            n_signals += 1
            hurst = np.nan
            if hgate:
                # lazy R/S on trailing log-prices (own calendar -> use P
                # marks; last HURST_WIN bench days ending at i)
                lo = max(0, i - HURST_WIN + 1)
                seg = Pp[t][lo:i + 1]
                seg = seg[np.isfinite(seg) & (seg > 0)]
                if len(seg) >= 50:
                    # R/S on log-returns, not price levels — levels
                    # double-integrate and saturate near H~1
                    hurst = hurst_rs(np.diff(np.log(seg)))
                if not np.isfinite(hurst) or hurst >= HURST_MAX:
                    n_blocked_hurst += 1
                    continue
            cands.append((az, t, direction, z, hurst))
        cands.sort(key=lambda c: -c[0])
        slots = MAX_POS - len(positions)
        for az, t, direction, z, hurst in cands[:max(slots, 0)]:
            px = Pp[t][i]
            if not (np.isfinite(px) and px > 0):
                continue
            notional = FRAC * eq
            qty = notional / px
            cost = COST_SIDE * notional
            eq -= cost
            positions[t] = {
                "dir": direction, "qty": qty, "entry_px": px,
                "entry_i": i, "entry_date": d, "last_px": px,
                "z_entry": z, "vol_ratio": float(VR[t][i])
                if np.isfinite(VR[t][i]) else np.nan,
                "hurst": hurst,
            }
            turnover_today += notional / max(eq, 1e-9)
        # 4) ledger row
        gross_exp = 0.0
        hold = []
        for t, pos in positions.items():
            px = Pp[t][i]
            if np.isfinite(px) and px > 0:
                gross_exp += abs(pos["qty"] * px)
                hold.append(t)
            pos["last_px"] = px if np.isfinite(px) and px > 0 \
                else pos["last_px"]
        rows.append({
            "date": str(d.date()), "eq": round(eq, 6),
            "bench_eq": round(float(bench.iloc[i] / bench0), 6),
            "n_hold": len(positions),
            "gross_exposure": round(gross_exp / max(eq, 1e-9), 4),
            "turnover_bps": round(turnover_today * 1e4, 1),
            "holdings": ",".join(sorted(hold))[:240],
        })
        prev_i = i

    # force-close remaining positions at last mark
    for t, pos in positions.items():
        px = Pp[t][len(cal) - 1]
        px = px if np.isfinite(px) and px > 0 else pos["last_px"]
        gross = pos["dir"] * (px / pos["entry_px"] - 1)
        episodes.append({
            "episode_id": f"{variant['name']}-{t}-{len(episodes):05d}",
            "variant": variant["name"], "ticker": t, "side": pos["dir"],
            "entry_date": str(pos["entry_date"].date()),
            "exit_date": str(cal[-1].date()),
            "entry_px": pos["entry_px"], "exit_px": px,
            "gross_ret_pct": r2(gross * 100, 4),
            "net_ret_pct": r2(((1 + gross) * (1 - COST_SIDE) ** 2
                               - 1) * 100, 4),
            "holding_days": int(len(cal) - 1 - pos["entry_i"]),
            "z_entry": r2(pos["z_entry"], 3), "z_exit": None,
            "vol_ratio_entry": r2(pos["vol_ratio"], 3),
            "hurst_entry": r2(pos["hurst"], 3),
            "exit_reason": "data-end", "entry_i": pos["entry_i"],
            "exit_i": len(cal) - 1,
        })

    led = pd.DataFrame(rows)
    diag = {"n_signals_seen": n_signals,
            "n_blocked_hurst": n_blocked_hurst,
            "n_blocked_long_only_shorts": n_blocked_trust,
            "n_episodes": len(episodes)}
    return led, episodes, diag


def equity_metrics(led, bench):
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    b = bench.reindex(eq.index).ffill()
    bench_eq = pd.Series(led["bench_eq"].astype(float).values,
                         index=eq.index)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dr = eq.pct_change().dropna()
    bdr = bench_eq.pct_change().dropna()
    total = float(eq.iloc[-1] / eq.iloc[0] - 1)
    bench_total = float(bench_eq.iloc[-1] / bench_eq.iloc[0] - 1)
    return {
        "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
        "years": r2(yrs),
        "total_ret_pct": r2(total * 100),
        "cagr_pct": r2(((1 + total) ** (1 / yrs) - 1) * 100) if yrs else None,
        "sharpe": r2(dr.mean() / dr.std() * np.sqrt(252))
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": r2((eq / eq.cummax() - 1).min() * 100),
        "exposure_pct": r2(led["n_hold"].astype(float).gt(0).mean() * 100),
        "mean_gross_exposure": r2(led["gross_exposure"].astype(float).mean()),
        "benchmark": {
            "label": "SET100 index buy-hold",
            "total_ret_pct": r2(bench_total * 100),
            "cagr_pct": r2(((1 + bench_total) ** (1 / yrs) - 1) * 100)
            if yrs else None,
            "sharpe": r2(bdr.mean() / bdr.std() * np.sqrt(252))
            if len(bdr) > 2 and bdr.std() else None,
            "maxdd_pct": r2((bench_eq / bench_eq.cummax() - 1).min() * 100),
        },
        "excess_total_vs_benchmark_pct": r2((total - bench_total) * 100),
    }


# ---------------------------------------------------------------- oracle

def episode_oracle(bundle, ep, cost_side=COST_SIDE):
    """Oracle capture for one episode via oracle_replay.window_episode.

    Builds a pseudo-price curve on the episode's own mark path:
      long  V = P/Pe           (exact endpoint gross return)
      short V = 2 - P/Pe       (mirror; exact endpoint gross return)
    window_episode then finds best positive sub-trades on that curve;
    both actual and oracle returns are netted of the same per-side cost.
    Returns dict or None.
    """
    import oracle_replay as oracle
    cal = bundle["cal"]
    Pp = bundle["panels"]["P"]
    t = ep["ticker"]
    if t not in Pp:
        return None
    i0, i1 = int(ep["entry_i"]), int(ep["exit_i"])
    if i1 <= i0:
        return None
    prices = pd.Series(Pp[t][i0:i1 + 1], dtype=float).ffill().values
    if not np.isfinite(prices[0]) or prices[0] <= 0:
        return None
    pe = prices[0]
    if ep["side"] < 0:
        v = 2.0 - prices / pe
    else:
        v = prices / pe
    if np.any(v <= 0):
        return None  # mirror went nonpositive (price >2x vs short)
    dates = cal[i0:i1 + 1]
    raw = bundle["panels"]["R"][t][i0:i1 + 1]
    ffilled = (~np.isfinite(raw)).astype(int).tolist()
    df = pd.DataFrame({"date": dates, "px": v,
                       "is_ffilled": ffilled})
    net_actual = ep["net_ret_pct"]
    gross_actual = ep["gross_ret_pct"]
    w = oracle.window_episode(df, 0, len(df) - 1, "px",
                              ep["episode_id"], "mr-episode-oracle",
                              ep["variant"], ep["ticker"],
                              tradable=(np.array(ffilled) == 0).tolist())
    if not w:
        return None
    oracle.apply_roundtrip_cost(w, net_actual, cost_side)
    w["actual_gross_return_pct"] = gross_actual
    w["side"] = "short" if ep["side"] < 0 else "long"
    w["variant"] = ep["variant"]
    w["ticker"] = ep["ticker"]
    w["exit_reason"] = ep["exit_reason"]
    w["vol_ratio_entry"] = ep["vol_ratio_entry"]
    w["holding_days"] = ep["holding_days"]
    return w


def oracle_aggregate(episodes):
    """Aggregate oracle episode dicts like oracle_replay.aggregate."""
    import oracle_replay as oracle
    out = {"episodes": len(episodes)}
    if not episodes:
        return out
    def vals(key):
        # pd.notna — records rebuilt via DataFrame.to_dict("records")
        # carry NaN (not None) for missing oracle fields
        return np.array([e[key] for e in episodes
                         if pd.notna(e.get(key))], dtype=float)
    for key in ("actual_return_pct", "hindsight_capture_pct",
                "constrained_capture_pct", "hindsight_regret_pp"):
        arr = vals(key)
        if len(arr):
            out[key] = {"mean": r2(float(np.nanmean(arr)), 2),
                        "median": r2(float(np.nanmedian(arr)), 2)}
    for prefix in ("hindsight", "constrained"):
        rr = [e[f"{prefix}_return_pct"] for e in episodes
              if pd.notna(e.get(f"{prefix}_return_pct"))]
        if rr:
            out[f"{prefix}_oracle_return_pct"] = {
                "mean": r2(float(np.mean(rr)), 2),
                "median": r2(float(np.median(rr)), 2)}
    return out


# ---------------------------------------------------------------- fx/xau

def single_series_eval(df, name, start):
    """Same z-fade rules on one daily series (USD/THB, XAU)."""
    close = df["close"].astype(float).dropna()
    close = close[close > 0]
    logp = np.log(close)
    y = logp - logp.rolling(DEV_WIN).mean()
    dy, yl = y.diff(), y.shift(1)
    m = (yl.notna() & dy.notna()).values
    kappa = np.nan
    hl = np.nan
    if m.sum() >= 100:
        X = np.column_stack([np.ones(m.sum()), yl.values[m]])
        beta, *_ = np.linalg.lstsq(X, dy.values[m], rcond=None)
        kappa = float(-beta[1])
        hl = float(np.log(2) / kappa) if kappa > 0 else np.nan
    w = int(min(max(round(2 * hl), W_MIN), W_MAX)) \
        if np.isfinite(hl) and kappa > 0 else W63
    ma, sd = close.rolling(w).mean(), close.rolling(w).std()
    z = ((close - ma) / sd).replace([np.inf, -np.inf], np.nan)

    # ADF on deviation
    adf_p = None
    try:
        from statsmodels.tsa.stattools import adfuller
        yd = y.dropna()
        if len(yd) >= 100:
            adf_p = r2(adfuller(yd.values, regression="c",
                                autolag="AIC")[1], 4)
    except Exception:  # noqa: BLE001
        pass

    # sim: single position, symmetric fade, close-signal convention
    eq = 1.0
    bench0 = float(close.iloc[0])
    pos = None
    rows, eps = [], []
    dates = close.index
    start_ts = pd.Timestamp(start)
    for i, d in enumerate(dates):
        if d < start_ts:
            continue
        px = float(close.iloc[i])
        if pos is not None and i > 0:
            p_prev = float(close.iloc[i - 1])
            eq += pos["dir"] * pos["qty"] * (px - p_prev)
        zz = float(z.iloc[i]) if i < len(z) else np.nan
        if pos is not None:
            reason = None
            if np.isfinite(zz):
                if abs(zz) < EXIT_Z:
                    reason = "target"
                elif abs(zz) > STOP_Z:
                    reason = "stop"
            if reason:
                gross = pos["dir"] * (px / pos["entry_px"] - 1)
                eq -= COST_SIDE * pos["qty"] * px
                eps.append({
                    "variant": f"fxau-{name}", "ticker": name,
                    "side": pos["dir"],
                    "entry_date": str(pos["entry_date"].date()),
                    "exit_date": str(d.date()),
                    "gross_ret_pct": r2(gross * 100, 4),
                    "net_ret_pct": r2(((1 + gross)
                                       * (1 - COST_SIDE) ** 2 - 1) * 100, 4),
                    "holding_days": int(i - pos["entry_i"]),
                    "z_entry": r2(pos["z_entry"], 3),
                    "z_exit": r2(zz, 3) if np.isfinite(zz) else None,
                    "exit_reason": reason,
                    "entry_i": int(pos["entry_i"]), "exit_i": int(i),
                })
                pos = None
        else:
            if np.isfinite(zz) and ENTER_Z < abs(zz) <= STOP_Z:
                direction = -1 if zz > 0 else 1
                notional = FRAC * eq
                pos = {"dir": direction, "qty": notional / px,
                       "entry_px": px, "entry_date": d,
                       "entry_i": i, "z_entry": zz}
                eq -= COST_SIDE * notional
        rows.append({"date": str(d.date()), "eq": round(eq, 6),
                     "bench_eq": round(px / bench0, 6),
                     "n_hold": 1 if pos else 0,
                     "gross_exposure": round(pos["qty"] * px / eq, 4)
                     if pos else 0.0,
                     "turnover_bps": 0.0,
                     "holdings": name if pos else ""})
    led = pd.DataFrame(rows)
    metrics = equity_metrics(led, pd.Series(close.values,
                                            index=close.index))
    metrics["kappa"] = r2(kappa, 5)
    metrics["hl_days"] = r2(hl, 1) if np.isfinite(hl) else None
    metrics["z_window"] = w
    metrics["adf_dev_p"] = adf_p
    metrics["n_episodes"] = len(eps)
    metrics["cost_model"] = "0.15% per side on position notional"
    return metrics, eps


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pit-csv", default=None)
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--bench", default="set100.csv")
    ap.add_argument("--stocks-sub", default="set_pit_stocks")
    ap.add_argument("--limit-tickers", type=int, default=0)
    ap.add_argument("--skip-fxau", action="store_true")
    ap.add_argument("--jobs", type=int, default=6,
                    help="processes for per-series ADF/OU diagnostics")
    ap.add_argument("--reuse-stats", default=None,
                    help="CSV of prior series-diagnostics to skip Phase A")
    a = ap.parse_args()

    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    print("[mr] building stock panels...", flush=True)
    pre_stats = None
    if a.reuse_stats:
        sdf = pd.read_csv(a.reuse_stats)
        pre_stats = []
        for _, row in sdf.iterrows():
            d = row.to_dict()
            for c in ("trusted", "adf_dev_pass5", "adf_px_pass5"):
                if c in d:
                    d[c] = bool(d[c]) if pd.notna(d[c]) else False
            if "z_window" in d and pd.isna(d["z_window"]):
                d["z_window"] = None
            if pd.isna(d.get("n_obs")):
                d["error"] = "no stats in reused csv"
            pre_stats.append(d)
        print(f"[mr] reusing {len(pre_stats)} stats rows from "
              f"{a.reuse_stats}", flush=True)
    bundle = build_stock_panels(a.data, a.stocks_sub, a.bench,
                                limit_tickers=a.limit_tickers or None,
                                jobs=a.jobs, pregenerated_stats=pre_stats)
    cal, bench = bundle["cal"], bundle["bench"]
    print(f"[mr] {len(bundle['tickers'])} tickers, "
          f"{len(cal)} bench days {cal[0].date()}..{cal[-1].date()}",
          flush=True)

    # ---- diagnostics summary
    stats = pd.DataFrame(bundle["stats"])
    trusted = stats[stats["trusted"] == True] \
        if "trusted" in stats.columns else stats.iloc[0:0]
    diag = {
        "n_series": int(len(stats)),
        "n_trusted": int(len(trusted)),
        "adf_dev_pass5": int(stats.get("adf_dev_pass5", pd.Series(dtype=bool))
                             .fillna(False).sum())
        if "adf_dev_pass5" in stats else 0,
        "adf_px_pass5": int(stats.get("adf_px_pass5", pd.Series(dtype=bool))
                            .fillna(False).sum())
        if "adf_px_pass5" in stats else 0,
        "kappa_pos": int((stats.get("kappa", pd.Series(dtype=float)) > 0)
                         .sum()) if "kappa" in stats else 0,
        "hl_days_median": r2(trusted.get("hl_days", pd.Series(dtype=float))
                             .median(), 1),
        "z_window_dist": trusted.get("z_window", pd.Series(dtype=float))
        .value_counts().sort_index().to_dict()
        if "z_window" in trusted else {},
    }
    stats.to_csv(outdir / "series-diagnostics.csv", index=False)

    # ---- variants
    variants = [
        {"name": "mr-z-sym", "long_only": False, "hurst_gate": False,
         "zkey": "Z"},
        {"name": "mr-z-sym-h", "long_only": False, "hurst_gate": True,
         "zkey": "Z"},
        {"name": "mr-z-long", "long_only": True, "hurst_gate": False,
         "zkey": "Z"},
        {"name": "mr-z-long-h", "long_only": True, "hurst_gate": True,
         "zkey": "Z"},
        {"name": "mr-z-sym-w63", "long_only": False, "hurst_gate": False,
         "zkey": "Z63"},
    ]
    results = {}
    all_episodes = []
    all_oracle = []
    cand_cache = {}
    for v in variants:
        zk = v["zkey"]
        if zk not in cand_cache:
            print(f"[mr] building candidates for {zk}...", flush=True)
            cand_cache[zk] = build_candidates(bundle, zk)
        print(f"[mr] sim {v['name']}...", flush=True)
        led, eps, vdiag = simulate(bundle, v, cand_cache[zk],
                                   start=a.start)
        results[v["name"]] = {
            "metrics": equity_metrics(led, bench),
            "diag": vdiag,
            "cost_model": "0.15% per side on position notional (~30bp RT)",
            "rules": ("z=(close-MA(w))/SD(w), w=clip(2*OU half-life,10,126);"
                      " enter |z|>2 fade (2<|z|<=3.5), exit |z|<0.5,"
                      " stop |z|>3.5; max 10 positions x 10% equity;"
                      " SET100 PIT members + 45d liveness;"
                      + (" long-only" if v["long_only"] else " symmetric")
                      + (" + Hurst<0.45 gate" if v["hurst_gate"] else "")),
        }
        # per-episode oracle via pseudo-price curves
        for ep in eps:
            try:
                w = episode_oracle(bundle, ep)
            except Exception:  # noqa: BLE001
                w = None
            if w:
                w["variant"] = v["name"]
                all_oracle.append(w)
        all_episodes.extend(eps)
        led.to_csv(outdir / f"ledger_{v['name']}.csv", index=False)

    # dump episode/oracle detail early — post-processing below is
    # best-effort and must not be able to lose these artifacts
    if all_episodes:
        pd.DataFrame(all_episodes).to_csv(
            outdir / "episodes-detail.csv", index=False)
    if all_oracle:
        pd.DataFrame(all_oracle).to_csv(
            outdir / "oracle-episodes.csv", index=False)

    # canonical basket-position artifacts for the long-only variant
    # (real prices, schema-conformant) -> standard oracle_replay path
    lo_eps = [e for e in all_episodes if e["variant"] == "mr-z-long"]
    try:
        lot_rows, path_rows, ep_rows = build_canonical_positions(
            bundle, lo_eps, "mean-reversion-z", "pit_set100")
    except Exception as e:  # noqa: BLE001
        print(f"[mr] canonical positions failed: {e}", flush=True)
        lot_rows = pd.DataFrame()
    canonical_oracle = {"episodes": 0, "note": "no closed long episodes"}
    if not lot_rows.empty:
        try:
            import oracle_replay as oracle
            epdf = pd.DataFrame(ep_rows)
            pathdf = pd.DataFrame(path_rows)
            pos_eps = oracle.basket_position_episodes(epdf, pathdf)
            canonical_oracle = {
                "strategy_id": "mean-reversion-z-long",
                "universe": "pit_set100",
                "aggregate": oracle_aggregate(pos_eps),
                "episodes": len(pos_eps),
            }
        except Exception as e:  # noqa: BLE001
            print(f"[mr] canonical oracle failed: {e}", flush=True)
            canonical_oracle["error"] = str(e)[:200]
        pd.DataFrame(lot_rows).to_csv(
            outdir / "basket-position-lots.csv", index=False)
        pd.DataFrame(path_rows).to_csv(
            outdir / "basket-position-paths.csv", index=False)
        pd.DataFrame(ep_rows).to_csv(
            outdir / "basket-position-episodes.csv", index=False)

    # ---- episode-level overlay analysis (best-effort)
    epdf_all = pd.DataFrame(all_episodes)
    overlay = {}
    try:
        if not epdf_all.empty:
            for name, grp in epdf_all.groupby("variant"):
                overlay[name] = episode_group_stats(grp)
            # volume climax split (all variants pooled, longs+shorts)
            e = epdf_all.copy()
            e["climax"] = np.where(e["vol_ratio_entry"] >= 3, "climax>=3x",
                                   np.where(e["vol_ratio_entry"] >= 1.5,
                                            "elevated 1.5-3x", "quiet <1.5x"))
            e.loc[e["vol_ratio_entry"].isna(), "climax"] = "no-vol"
            overlay["_volume_climax"] = {
                k: {"n": int(len(g)),
                    "mean_net_ret_pct": r2(g["net_ret_pct"].mean(), 3),
                    "median_net_ret_pct": r2(g["net_ret_pct"].median(), 3),
                    "win_rate_pct": r2((g["net_ret_pct"] > 0).mean() * 100, 1),
                    "mean_gross_ret_pct": r2(g["gross_ret_pct"].mean(), 3)}
                for k, g in e.groupby("climax")}
            # side split
            overlay["_side"] = {
                k: {"n": int(len(g)),
                    "mean_net_ret_pct": r2(g["net_ret_pct"].mean(), 3),
                    "median_net_ret_pct": r2(g["net_ret_pct"].median(), 3),
                    "win_rate_pct": r2((g["net_ret_pct"] > 0).mean() * 100, 1)}
                for k, g in e.groupby(
                    np.where(e["side"] < 0, "short", "long"))}
            # oracle by side/climax — group raw dicts; a DataFrame
            # round-trip turns None into NaN and poisons aggregates
            if all_oracle:
                by_side, by_climax = {}, {}
                for w in all_oracle:
                    by_side.setdefault(w.get("side"), []).append(w)
                    vr = w.get("vol_ratio_entry")
                    if not pd.notna(vr):
                        cl = "no-vol"
                    elif vr >= 3:
                        cl = "climax>=3x"
                    elif vr >= 1.5:
                        cl = "elevated"
                    else:
                        cl = "quiet"
                    by_climax.setdefault(cl, []).append(w)
                overlay["_oracle_by_side"] = {
                    k: oracle_aggregate(v) for k, v in by_side.items()}
                overlay["_oracle_by_climax"] = {
                    k: oracle_aggregate(v) for k, v in by_climax.items()}
    except Exception as e:  # noqa: BLE001
        overlay["_error"] = str(e)[:300]

    # ---- fx/xau sensitivity
    fxau = {}
    if not a.skip_fxau:
        for name, fn in (("usd_thb", "usd_thb.csv"), ("xau_usd", "xau_usd.csv")):
            try:
                df = load_csv_series(a.data, fn)
                met, feps = single_series_eval(df, name, a.start)
                fxau[name] = {"metrics": met, "episodes": feps}
            except Exception as e:  # noqa: BLE001
                fxau[name] = {"error": str(e)[:200]}

    # ---- oracle aggregates per variant (raw dicts — see vals() note)
    oracle_by_variant = {}
    if all_oracle:
        by_var = {}
        for w in all_oracle:
            by_var.setdefault(w.get("variant"), []).append(w)
        for vn, g in by_var.items():
            oracle_by_variant[vn] = oracle_aggregate(g)
    oracle_all = oracle_aggregate(all_oracle) if all_oracle else {}

    payload = {
        "schema_version": "mean-reversion-eval/v1",
        "card": "god-mean-reversion",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "window": [a.start, str(cal[-1].date())],
        "cost_model": "0.15% per side on position notional (~30bp RT)",
        "diagnostics": diag,
        "variants": {k: {kk: vv for kk, vv in v.items()
                         if not kk.startswith("_")}
                     for k, v in results.items()},
        "oracle": {"per_variant": oracle_by_variant,
                   "all_episodes": oracle_all,
                   "canonical_long_only": canonical_oracle},
        "overlays": overlay,
        "fxau_sensitivity": {
            k: ({kk: vv for kk, vv in v.items() if kk != "episodes"}
                if "metrics" in v else v)
            for k, v in fxau.items()},
    }
    (outdir / "mean-reversion-eval.json").write_text(
        json.dumps(payload, indent=2, default=str) + "\n")

    # episode detail CSV
    if not epdf_all.empty:
        epdf_all.to_csv(outdir / "episodes-detail.csv", index=False)
    if all_oracle:
        pd.DataFrame(all_oracle).to_csv(
            outdir / "oracle-episodes.csv", index=False)

    # strip ledgers from payload variants already written as csv
    print(json.dumps({"ok": True, "out": str(outdir),
                      "diagnostics": diag,
                      "variants": {k: v["metrics"]["total_ret_pct"]
                                   for k, v in results.items()}},
                     indent=2))


LOT_COLS = [
    "lot_id", "strategy_id", "universe", "ticker", "status",
    "entry_date", "exit_date", "exit_rebalance_date", "entry_close",
    "exit_close", "entry_weight", "trading_days", "actual_gross_return_pct",
    "actual_net_return_pct", "mfe_pct", "mae_pct", "continues_next",
    "n_missing_close_days", "source_file",
]
PATH_COLS = [
    "lot_id", "strategy_id", "universe", "ticker", "date", "day_index",
    "close_raw", "close_used", "close_oracle", "is_ffilled",
    "ret_since_entry_pct",
]
EP_COLS = [
    "episode_id", "strategy_id", "universe", "ticker", "status",
    "entry_date", "exit_date", "exit_rebalance_date", "entry_close",
    "exit_close", "entry_weight", "trading_days", "n_lots", "lot_ids",
    "actual_gross_return_pct", "actual_net_return_pct", "mfe_pct",
    "mae_pct", "n_missing_close_days", "end_reason", "source_file",
]


def build_canonical_positions(bundle, eps, strategy_id, universe):
    """Emit basket-position-schema lots/paths/episodes for closed LONG
    episodes using real (untransformed) prices so the standard
    oracle_replay.basket_position_episodes path applies unchanged."""
    cal = bundle["cal"]
    Pp = bundle["panels"]["P"]
    R = bundle["panels"]["R"]
    lots, paths, episodes = [], [], []
    for k, ep in enumerate(eps):
        if ep["side"] < 0:
            continue
        t = ep["ticker"]
        if t not in Pp:
            continue
        i0, i1 = int(ep["entry_i"]), int(ep["exit_i"])
        dates = cal[i0:i1 + 1]
        px_used = Pp[t][i0:i1 + 1].astype(float)
        px = pd.Series(px_used).ffill().values  # unbounded oracle marks
        raw = R[t][i0:i1 + 1]
        if len(dates) < 2 or not np.isfinite(px[0]) or px[0] <= 0:
            continue
        lot_id = f"{strategy_id}-{universe}-l{k + 1:05d}"
        entry_close = float(px[0])
        exit_close = float(px[-1])
        gross = (exit_close / entry_close - 1) * 100
        rel = px / entry_close - 1
        lots.append({
            "lot_id": lot_id, "strategy_id": strategy_id,
            "universe": universe, "ticker": t, "status": "closed",
            "entry_date": str(dates[0].date()),
            "exit_date": str(dates[-1].date()),
            "exit_rebalance_date": "", "entry_close": entry_close,
            "exit_close": exit_close, "entry_weight": FRAC,
            "trading_days": int(len(dates)),
            "actual_gross_return_pct": round(gross, 6),
            "actual_net_return_pct": round(
                ((1 + gross / 100) * (1 - COST_SIDE) ** 2 - 1) * 100, 6),
            "mfe_pct": round(float(np.nanmax(rel)) * 100, 6),
            "mae_pct": round(float(np.nanmin(rel)) * 100, 6),
            "continues_next": False,
            "n_missing_close_days": int((~np.isfinite(raw)).sum()),
            "source_file": f"{universe}/{t}.csv",
        })
        for di, (dd, pvu, pvo, rv) in enumerate(
                zip(dates, px_used, px, raw)):
            paths.append({
                "lot_id": lot_id, "strategy_id": strategy_id,
                "universe": universe, "ticker": t,
                "date": str(dd.date()), "day_index": int(di),
                "close_raw": round(float(rv), 6)
                if np.isfinite(rv) else "",
                "close_used": round(float(pvu), 6)
                if np.isfinite(pvu) else "",
                "close_oracle": round(float(pvo), 6)
                if np.isfinite(pvo) else "",
                "is_ffilled": int(not np.isfinite(rv)),
                "ret_since_entry_pct": round(
                    (pvo / entry_close - 1) * 100, 6)
                if np.isfinite(pvo) else "",
            })
        episodes.append({
            "episode_id": f"{strategy_id}-{universe}-e{k + 1:05d}",
            "strategy_id": strategy_id, "universe": universe,
            "ticker": t, "status": "closed",
            "entry_date": str(dates[0].date()),
            "exit_date": str(dates[-1].date()),
            "exit_rebalance_date": "", "entry_close": entry_close,
            "exit_close": exit_close, "entry_weight": FRAC,
            "trading_days": int(len(dates)), "n_lots": 1, "lot_ids": lot_id,
            "actual_gross_return_pct": round(gross, 6),
            "actual_net_return_pct": round(
                ((1 + gross / 100) * (1 - COST_SIDE) ** 2 - 1) * 100, 6),
            "mfe_pct": round(float(np.nanmax(rel)) * 100, 6),
            "mae_pct": round(float(np.nanmin(rel)) * 100, 6),
            "n_missing_close_days": int((~np.isfinite(raw)).sum()),
            "end_reason": ep["exit_reason"],
            "source_file": f"{universe}/{t}.csv",
        })
    return (pd.DataFrame(lots, columns=LOT_COLS),
            pd.DataFrame(paths, columns=PATH_COLS),
            pd.DataFrame(episodes, columns=EP_COLS))


def episode_group_stats(grp):
    return {
        "n": int(len(grp)),
        "mean_net_ret_pct": r2(grp["net_ret_pct"].mean(), 3),
        "median_net_ret_pct": r2(grp["net_ret_pct"].median(), 3),
        "win_rate_pct": r2((grp["net_ret_pct"] > 0).mean() * 100, 1),
        "mean_gross_ret_pct": r2(grp["gross_ret_pct"].mean(), 3),
        "mean_hold_days": r2(grp["holding_days"].mean(), 1),
        "exit_reasons": grp["exit_reason"].value_counts().to_dict(),
    }


if __name__ == "__main__":
    main()
