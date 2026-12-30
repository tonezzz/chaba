#!/usr/bin/env python3
"""candle_screen.py — candlestick-pattern family screen (card
edge-exhaust-candlestick-screen / MED-2551).

Two legs over the same 14 detectors in scripts/candle-backtest.py:

  daily    SET PIT member-gated universe (set_pit_stocks/*.csv,
           SET50 u SET100 membership intervals from
           set_constituents_pit.csv) — long history, includes delisted.
  intraday set_intraday/*_1h.csv archive, top-N liquid names by
           trailing median daily turnover — ~2y of 1h bars.

Per pattern x horizon {1,5,20}d cell:
  * signal forward returns pooled across symbols
  * baseline = every bar's forward return, collapsed to one obs per
    calendar day (clustered_edge.day_baselines)
  * edge/t/p via daily_collapsed_edge + Newey-West lag h-1
    (cross-correlation aware — the v1 pooled-Welch t-stats were
    inflated by overlapping signals)
  * IS/OOS split-half on the per-day edge series
  * BH-FDR q=0.05 across the leg's pattern x horizon grid
  * cost: flat 30bp round trip = registry 0.15%/side convention

Verdict per cell: survives = BH-reject AND mean_net > 0 AND the edge
sign is consistent across IS / OOS / full. Survivors are *candidates*
for the strategy registry — this screen never promotes directly.

Data note: set_pit_stocks / set_intraday / set_constituents_pit.csv are
gitignored lab data — pass --data-dir pointing at a checkout that has
them (e.g. the tony-dell exec checkout).

Usage:
    python experiments/trading-strategy-eval/candle_screen.py \
        --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out /tmp/candle_screen.json
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO / "scripts"))  # trading_core (OPS-3707)
ICT = ZoneInfo("Asia/Bangkok")

HORIZONS = (1, 5, 20)
COST_RT = 0.003          # registry 0.15%/side -> ~30bp round trip
FDR_Q = 0.05
MIN_BARS = 60            # min bars for a symbol to enter a leg
TOP_LIQUID = 30          # intraday leg universe size
MIN_INTRADAY_DAYS = 200  # min trading days for intraday symbols
INDEX_TICKERS = {"SET", "SET50", "SET100", "TDEX"}


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cb = _load_module("candle_backtest", REPO / "scripts" / "candle-backtest.py")
ce = _load_module("clustered_edge", ROOT / "clustered_edge.py")
sc = _load_module(
    "set_constituents",
    REPO / "experiments" / "gold-thb-usd-causality" / "live"
    / "set_constituents.py")


# ------------------------------------------------------------ helpers --

def _nw_stats(diffs, nw_lag):
    """mean + Newey-West t for a series of per-day edge diffs."""
    n = len(diffs)
    if n < 3:
        return dict(edge=float("nan"), t=float("nan"), n_days=n,
                    p=float("nan"))
    mean = sum(diffs) / n
    u = [x - mean for x in diffs]
    s2 = sum(x * x for x in u) / n
    for lag in range(1, min(nw_lag, n - 1) + 1):
        w = 1.0 - lag / (nw_lag + 1.0)
        cov = sum(u[i] * u[i - lag] for i in range(lag, n)) / n
        s2 += 2.0 * w * cov
    var_mean = s2 / n
    if var_mean <= 0:
        return dict(edge=mean, t=0.0, n_days=n, p=1.0)
    t = mean / math.sqrt(var_mean)
    return dict(edge=mean, t=float(t), n_days=n,
                p=math.erfc(abs(t) / math.sqrt(2.0)))


def _split_half(diffs):
    """IS/OOS edges from the per-day diff series (median-date split)."""
    n = len(diffs)
    if n < 6:
        return None, None
    mid = n // 2
    return diffs[:mid], diffs[mid:]


def _bh_flags(pvals, q=FDR_Q):
    """Benjamini-Hochberg reject flags aligned with pvals order."""
    m = len(pvals)
    order = np.argsort(pvals)
    ps = np.asarray(pvals)[order]
    thresh = np.arange(1, m + 1) / m * q
    below = ps <= thresh
    rejected = np.zeros(m, dtype=bool)
    if below.any():
        rejected[order[:int(np.max(np.nonzero(below))) + 1]] = True
    return rejected


def _panel_stats(sig_pairs_by_cell, base_pairs_by_h):
    """Run clustered_edge per cell; return {cell_key: stats}.

    sig_pairs_by_cell: {(pattern, h): [(date_str, ret), ...]}
    base_pairs_by_h:    {h: [(date_str, ret), ...]}  (every bar)
    """
    baselines = {h: ce.day_baselines(pairs)
                 for h, pairs in base_pairs_by_h.items()}
    out = {}
    for (name, h), pairs in sig_pairs_by_cell.items():
        if len(pairs) < 30:
            continue
        r = ce.daily_collapsed_edge(pairs, baselines[h], nw_lag=h - 1)
        is_d, oos_d = _split_half(r["daily_diffs"])
        is_s = _nw_stats(is_d, h - 1) if is_d else None
        oos_s = _nw_stats(oos_d, h - 1) if oos_d else None
        out[f"{name}|h{h}"] = dict(
            n_sig=len(pairs), n_days=r["n_days"],
            edge=r["edge"], t=r["t"], p=r["p"],
            mean_sig=r["mean_sig"],
            mean_net=(r["mean_sig"] - COST_RT
                      if r["mean_sig"] == r["mean_sig"] else None),
            is_edge=(is_s["edge"] if is_s else None),
            is_t=(is_s["t"] if is_s else None),
            oos_edge=(oos_s["edge"] if oos_s else None),
            oos_t=(oos_s["t"] if oos_s else None),
            is_n=(is_s["n_days"] if is_s else 0),
            oos_n=(oos_s["n_days"] if oos_s else 0))
    return out


def _verdicts(grid):
    """Attach bh_reject + survives; return (grid, survivors)."""
    keys = sorted(grid)
    rej = _bh_flags([grid[k]["p"] for k in keys])
    survivors = []
    for k, flag in zip(keys, rej):
        v = grid[k]
        v["bh_reject"] = bool(flag)
        edge = v["edge"]
        edge_ok = edge == edge  # not NaN
        same_sign = edge_ok and all(
            x is not None and x == x and math.copysign(1, x)
            == math.copysign(1, edge)
            for x in (v["is_edge"], v["oos_edge"]))
        v["survives"] = bool(
            flag and v["mean_net"] is not None and v["mean_net"] > 0
            and same_sign)
        if v["survives"]:
            survivors.append({"cell": k, **v})
    return grid, survivors


# ---------------------------------------------------------- daily leg --

def _member_mask(symbol, pit_csv):
    iv = []
    for idx in ("SET50", "SET100"):
        for vf, vt, _src in sc.member_span(idx, symbol, path=pit_csv):
            iv.append((vf, vt))
    iv.sort()
    starts = [a for a, _ in iv]

    def inside(d):
        i = bisect.bisect_right(starts, d) - 1
        return i >= 0 and d <= iv[i][1]
    return inside


def load_daily_symbol(csv_path, sym, pit_csv):
    try:
        df = pd.read_csv(csv_path)
    except Exception:
        return []
    if not {"date", "open", "high", "low", "close", "volume"} \
            <= set(df.columns):
        return []
    df = df.dropna(subset=["open", "high", "low", "close"])
    inside = _member_mask(sym, pit_csv)
    bars = []
    for r in df.itertuples(index=False):
        d = str(r.date)[:10]
        if not inside(d):
            continue
        ts = int(datetime.fromisoformat(d).replace(
            tzinfo=timezone.utc).timestamp())
        bars.append(cb.Bar(t=ts, o=float(r.open), h=float(r.high),
                           l=float(r.low), c=float(r.close),
                           v=float(r.volume or 0)))
    return bars


def run_daily(data_dir):
    stocks = data_dir / "set_pit_stocks"
    pit_csv = data_dir / "set_constituents_pit.csv"
    dets = cb._detectors()
    series = {}
    for f in sorted(stocks.glob("*.csv")):
        bars = load_daily_symbol(f, f.stem.upper(), pit_csv)
        if len(bars) >= MIN_BARS:
            series[f.stem.upper()] = bars

    sig_pairs = {n: defaultdict(list) for n in dets}
    base_pairs = {h: [] for h in HORIZONS}
    for sym, bars in series.items():
        rows = cb.forward_returns(bars, HORIZONS)
        dates = [datetime.fromtimestamp(b.t, timezone.utc)
                 .date().isoformat() for b in bars]
        for i, row in enumerate(rows):
            d = dates[i]
            for h in HORIZONS:
                if h in row:
                    base_pairs[h].append((d, row[h]))
        for name, idxs in cb.detect(bars).items():
            for i in idxs:
                row = rows[i]
                for h in HORIZONS:
                    if h in row:
                        sig_pairs[name][h].append((dates[i], row[h]))

    cells = {(n, h): pairs for n in dets for h in HORIZONS
             for pairs in [sig_pairs[n].get(h, [])]}
    grid = _panel_stats(cells, base_pairs)
    grid, survivors = _verdicts(grid)
    return dict(leg="daily", universe="set_pit_stocks member-gated "
                 "(SET50 u SET100 PIT)", symbols=len(series),
                 horizons=list(HORIZONS), cost_rt=COST_RT, fdr_q=FDR_Q,
                 grid=grid, survivors=survivors)


# ------------------------------------------------------- intraday leg --

def _ict_date(ts):
    return datetime.fromtimestamp(ts, ICT).date().isoformat()


def load_1h_symbol(path):
    df = pd.read_csv(path)
    if not {"ts", "open", "high", "low", "close", "volume"} \
            <= set(df.columns):
        return []
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df.sort_values("ts")
    return [cb.Bar(t=int(r.ts), o=float(r.open), h=float(r.high),
                   l=float(r.low), c=float(r.close),
                   v=float(r.volume or 0))
            for r in df.itertuples(index=False)]


def daily_turnover(bars):
    """Median daily close*volume (THB proxy) over the series."""
    by_day = defaultdict(lambda: [0.0, 0.0])
    for b in bars:
        d = _ict_date(b.t)
        by_day[d][0] += b.v
        by_day[d][1] = b.c
    vals = [v * c for v, c in by_day.values() if v > 0]
    return float(np.median(vals)) if vals else float("nan")


def _day_frame(bars):
    """Per-bar trading-day index + per-day last close, ICT dates."""
    dates = sorted({_ict_date(b.t) for b in bars})
    didx = {d: i for i, d in enumerate(dates)}
    last_close = {}
    bar_di = []
    for b in bars:
        d = _ict_date(b.t)
        bar_di.append(didx[d])
        last_close[d] = b.c            # bars sorted -> last write wins
    return dates, bar_di, last_close


def forward_returns_days(bars, horizons=HORIZONS):
    """rows[i][h] = last-bar close of trading day (day_i + h) / bar_i
    close - 1. Entry = signal bar's own 1h close; exit = that day's
    final 1h bar close."""
    dates, bar_di, last_close = _day_frame(bars)
    n_days = len(dates)
    rows = []
    for i, b in enumerate(bars):
        row = {}
        di = bar_di[i]
        for h in horizons:
            if di + h < n_days:
                row[h] = last_close[dates[di + h]] / b.c - 1.0
        rows.append(row)
    return rows, dates, bar_di


def run_intraday(data_dir, top_n=TOP_LIQUID):
    indir = data_dir / "set_intraday"
    files = sorted(indir.glob("*_1h.csv"))
    loaded = {}
    for f in files:
        ticker = f.name.split("_")[0].upper()
        if ticker in INDEX_TICKERS:
            continue
        bars = load_1h_symbol(f)
        n_days = len({_ict_date(b.t) for b in bars})
        if len(bars) >= MIN_BARS and n_days >= MIN_INTRADAY_DAYS:
            loaded[ticker] = bars

    # top-N liquid by median daily turnover
    turnover = {s: daily_turnover(b) for s, b in loaded.items()}
    ranked = sorted(turnover, key=lambda s: -turnover[s])
    universe = ranked[:top_n]

    dets = cb._detectors()
    sig_pairs = {n: defaultdict(list) for n in dets}
    base_pairs = {h: [] for h in HORIZONS}
    bars_per_day = []
    for sym in universe:
        bars = loaded[sym]
        n_days = len({_ict_date(b.t) for b in bars})
        bpd = len(bars) / n_days
        bars_per_day.append(bpd)
        # 10-day momentum filter on 1h bars ~= 10 * bars/day bars
        cb.TREND_LOOKBACK = max(2, int(round(10 * bpd)))
        rows, dates, _bar_di = forward_returns_days(bars, HORIZONS)
        for i, row in enumerate(rows):
            d = _ict_date(bars[i].t)
            for h in HORIZONS:
                if h in row:
                    base_pairs[h].append((d, row[h]))
        for name, idxs in cb.detect(bars).items():
            for i in idxs:
                row = rows[i]
                for h in HORIZONS:
                    if h in row:
                        sig_pairs[name][h].append(
                            (_ict_date(bars[i].t), row[h]))
    cb.TREND_LOOKBACK = 10    # restore module default

    cells = {(n, h): pairs for n in dets for h in HORIZONS
             for pairs in [sig_pairs[n].get(h, [])]}
    grid = _panel_stats(cells, base_pairs)
    grid, survivors = _verdicts(grid)
    return dict(
        leg="intraday_1h", universe=f"top-{top_n} liquid of "
        f"{len(loaded)} archive stocks", symbols=len(universe),
        symbols_list=universe,
        med_bars_per_day=float(np.median(bars_per_day)),
        horizons=list(HORIZONS), cost_rt=COST_RT, fdr_q=FDR_Q,
        grid=grid, survivors=survivors)


# ------------------------------------------------------------------ cli --

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, required=True,
                    help="dir containing set_pit_stocks/, set_intraday/, "
                         "set_constituents_pit.csv")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--legs", default="daily,intraday",
                    help="comma list: daily,intraday")
    ap.add_argument("--top-liquid", type=int, default=TOP_LIQUID)
    args = ap.parse_args()

    legs = [s.strip() for s in args.legs.split(",") if s.strip()]
    results = {}
    if "daily" in legs:
        print("[daily] loading set_pit_stocks ...", file=sys.stderr)
        results["daily"] = run_daily(args.data_dir)
        print(f"[daily] {results['daily']['symbols']} symbols, "
              f"{len(results['daily']['grid'])} cells", file=sys.stderr)
    if "intraday" in legs:
        print("[intraday] loading set_intraday 1h ...", file=sys.stderr)
        results["intraday_1h"] = run_intraday(args.data_dir,
                                              args.top_liquid)
        r = results["intraday_1h"]
        print(f"[intraday] {r['symbols']} symbols, "
              f"{len(r['grid'])} cells", file=sys.stderr)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(
        {"generated_at": datetime.now(timezone.utc).isoformat(),
         "horizons": list(HORIZONS), "cost_rt": COST_RT,
         "fdr_q": FDR_Q, "legs": results}, indent=1, default=str))
    for leg, r in results.items():
        surv = [s["cell"] for s in r["survivors"]]
        print(f"{leg}: cells={len(r['grid'])} survivors={surv}",
              file=sys.stderr)


if __name__ == "__main__":
    main()
