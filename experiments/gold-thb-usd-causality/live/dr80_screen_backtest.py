#!/usr/bin/env python3
"""dr80_screen_backtest.py — replay the DR80 buy-zone screen over
extended history (dr80-us-stock-screen; born 2027-01-01).

Sibling of set_screen_backtest.py with two DR80-specific twists:

1. EXTENDED HISTORY via stock_chart5y.json. The siamchart EOD store
   (data/set50_stocks/<T>.csv) only reaches ~2025-05, but the SET
   factsheet chart-comparison endpoint carries the same price series
   percent-normalised back to ~2022-09. Verified on overlap: daily
   returns identical (corr 1.0, constant scale ratio, AAPL80 n=399).
   Splice: rescale the chart5y cumulative index so it matches the
   siamchart close at the first overlapping session, then prepend the
   pre-siamchart portion. SMA200 warmup means zones become computable
   from ~mid-2023 instead of end-2025 — the backtest sample roughly
   triples and spans a real bear (2024-25) plus the 2026 bull.

2. CONTROLS that separate the two claims inside BUY_ZONE = (close >
   SMA200 AND r5 <= 0):
     random-all    — uniform random valid days (the original control)
     random-above  — random days already above SMA200: isolates the
                     r5<=0 dip-buying increment from the trend filter
   If zone entries beat random-all but not random-above, the edge is
   the trend filter, not the dip timing — very different advice.

Anti-cluster note: entries across tickers correlate in time (market
dips synchronise). Reported per-year splits so a single regime can't
hide inside the mean. Caveats: today's universe (survivorship — dead
DRs absent), close-only, no cost in fwd returns (cost model noted
separately), chart5y is close-only percent series — spliced levels
are proportional, not baht-accurate pre-2025.

Run:
  .venv/bin/python live/dr80_screen_backtest.py \
      [--data-dir PATH] [--factsheet-dir PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fetch_set50_stocks import DR80  # noqa: E402

SMA_N = 200
R5_N = 5
HORIZONS = [5, 10, 21, 63]          # trading days forward
MIN_OVERLAP = 60                    # min overlapping sessions to validate splice
OVERLAP_CORR_MIN = 0.995            # splice acceptance threshold
SEED = 42


def load_siamchart(data_dir: Path, t: str) -> pd.Series | None:
    p = data_dir / "set50_stocks" / f"{t}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    c = df["close"].astype(float).sort_index()
    return c[~c.index.duplicated()]


def load_chart5y(factsheet_dir: Path, t: str) -> pd.Series | None:
    p = factsheet_dir / t / "stock_chart5y.json"
    if not p.exists():
        return None
    try:
        q = json.load(p.open())["quotations"]
    except Exception:
        return None
    rows = [(pd.Timestamp(r["localDatetime"][:10]), r["stock"])
            for r in q if r.get("stock") is not None]
    if not rows:
        return None
    idx = pd.Series({d: 1 + v / 100.0 for d, v in rows}).sort_index()
    return idx[~idx.index.duplicated()]


def spliced_series(data_dir, factsheet_dir, t):
    """Extended close series + splice diagnostics for one ticker."""
    sc = load_siamchart(data_dir, t)
    c5 = load_chart5y(factsheet_dir, t)
    if sc is None:
        return None, {"ticker": t, "status": "no siamchart csv"}
    diag = {"ticker": t, "siam_rows": len(sc),
            "siam_start": str(sc.index[0].date())}
    if c5 is None:
        return sc, {**diag, "status": "siamchart only (no chart5y)"}
    overlap = sc.index.intersection(c5.index)
    if len(overlap) < MIN_OVERLAP:
        return sc, {**diag, "status": f"overlap too small ({len(overlap)})"}
    overlap = overlap.sort_values()
    # validate: daily-return correlation over the overlap
    ra = sc[overlap].pct_change().dropna()
    rb = c5[overlap].pct_change().dropna()
    both = pd.concat([ra, rb], axis=1).dropna()
    corr = both.iloc[:, 0].corr(both.iloc[:, 1]) if len(both) > 10 else 0
    diag["overlap_n"] = len(overlap)
    diag["overlap_ret_corr"] = round(float(corr), 4)
    if corr < OVERLAP_CORR_MIN:
        return sc, {**diag, "status": f"splice rejected (corr {corr:.3f})"}
    # rescale chart5y to price units at the first overlapping session
    d0 = overlap[0]
    scale = float(sc[d0]) / float(c5[d0])
    pre = c5[c5.index < sc.index[0]] * scale
    if len(pre) < 30:
        return sc, {**diag, "status": "chart5y adds <30 pre rows"}
    ext = pd.concat([pre, sc])
    ext = ext[~ext.index.duplicated()]
    diag["status"] = "spliced"
    diag["pre_rows_added"] = len(pre)
    diag["ext_start"] = str(ext.index[0].date())
    return ext, diag


def zones(c: pd.Series) -> pd.Series:
    sma = c.rolling(SMA_N).mean()
    r5 = c.pct_change(R5_N)
    z = pd.Series("", index=c.index)
    z[(c > sma) & (r5 <= 0)] = "BUY_ZONE"
    z[(c > sma) & (r5 > 0)] = "ABOVE"
    z[c <= sma] = "BELOW"
    z[sma.isna() | r5.isna()] = ""
    return z


def entries(z: pd.Series) -> list[pd.Timestamp]:
    v = z.values
    out = []
    for i in range(1, len(v)):
        if v[i] == "BUY_ZONE" and v[i - 1] != "BUY_ZONE":
            out.append(z.index[i])
    return out


def fwd_returns(c: pd.Series, when: list[pd.Timestamp]):
    """{horizon: [ret,...]} trading-day forward close-to-close."""
    pos = {d: i for i, d in enumerate(c.index)}
    arr = c.values
    out = {h: [] for h in HORIZONS}
    for d in when:
        i = pos.get(d)
        if i is None:
            continue
        for h in HORIZONS:
            if i + h < len(arr):
                out[h].append(arr[i + h] / arr[i] - 1)
    return out


def summarise(rows):
    if not rows:
        return {"n": 0}
    a = np.asarray(rows)
    return {"n": len(a), "mean_pct": round(float(a.mean()) * 100, 2),
            "hit": round(float((a > 0).mean()), 3),
            "med_pct": round(float(np.median(a)) * 100, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(HERE.parent / "data"))
    ap.add_argument("--factsheet-dir",
                    default=str(HERE.parent / "data" / "set50_factsheets"
                                / "api"))
    ap.add_argument("--out", default=str(
        HERE.parent / "reports" / "dr80_screen_backtest.md"))
    args = ap.parse_args()
    data_dir, fs_dir = Path(args.data_dir), Path(args.factsheet_dir)
    rng = random.Random(SEED)

    diags, series = [], {}
    for t in DR80:
        s, d = spliced_series(data_dir, fs_dir, t)
        diags.append(d)
        if s is not None and len(s) >= SMA_N + 30:
            series[t] = s

    ev_rows, rnd_all_rows, rnd_above_rows = (defaultdict(list)
                                             for _ in range(3))
    per_year = defaultdict(lambda: defaultdict(list))
    n_entries_total = 0
    for t, c in sorted(series.items()):
        z = zones(c)
        ev = entries(z)
        n_entries_total += len(ev)
        valid = [d for d in z.index if z[d] in ("BUY_ZONE", "ABOVE")]
        valid_nonentry = [d for d in valid if d not in set(ev)]
        above_nonentry = [d for d in z.index
                          if z[d] == "ABOVE" and d not in set(ev)]
        rnd_all = rng.sample(valid_nonentry, min(len(ev), len(valid_nonentry))) if ev else []
        rnd_above = rng.sample(above_nonentry, min(len(ev), len(above_nonentry))) if ev else []
        for h, rets in fwd_returns(c, ev).items():
            ev_rows[h] += rets
        # per-year attribution (21d)
        pos = {d: i for i, d in enumerate(c.index)}
        for d in ev:
            i = pos[d]
            if i + 21 < len(c.values):
                per_year[str(d.year)][21].append(c.values[i + 21] / c.values[i] - 1)
        for h, rets in fwd_returns(c, rnd_all).items():
            rnd_all_rows[h] += rets
        for h, rets in fwd_returns(c, rnd_above).items():
            rnd_above_rows[h] += rets

    L = ["# DR80 buy-zone screen backtest — extended chart5y history", "",
         f"_generated {pd.Timestamp.now().isoformat()[:19]} by live/dr80_screen_backtest.py_", ""]
    spliced = [d for d in diags if d.get("status") == "spliced"]
    L += ["## splice diagnostics", "",
          f"- universe {len(DR80)} tickers; usable series {len(series)}; "
          f"chart5y-spliced {len(spliced)}",
          f"- total zone-entry events: {n_entries_total}", ""]
    L.append("| ticker | status | siam start | ext start | pre rows | overlap corr |")
    L.append("|---|---|---|---|---|---|")
    for d in diags:
        L.append(f"| {d['ticker']} | {d.get('status')} | "
                 f"{d.get('siam_start','-')} | {d.get('ext_start','-')} | "
                 f"{d.get('pre_rows_added','-')} | {d.get('overlap_ret_corr','-')} |")
    L += ["", "## headline — zone entries vs controls", "",
          "| horizon | entries mean% | hit | random-all mean% | hit | random-above-sma mean% | hit |",
          "|---|---|---|---|---|---|---|"]
    for h in HORIZONS:
        e, ra, rb = summarise(ev_rows[h]), summarise(rnd_all_rows[h]), summarise(rnd_above_rows[h])
        L.append(f"| {h}d | {e.get('mean_pct','-')} (n={e.get('n',0)}) | {e.get('hit','-')} | "
                 f"{ra.get('mean_pct','-')} (n={ra.get('n',0)}) | {ra.get('hit','-')} | "
                 f"{rb.get('mean_pct','-')} (n={rb.get('n',0)}) | {rb.get('hit','-')} |")
    L += ["", "## per-year split (21d forward, entries only)", "",
          "| year | n | mean% | hit |", "|---|---|---|---|"]
    for y in sorted(per_year):
        s = summarise(per_year[y][21])
        L.append(f"| {y} | {s.get('n',0)} | {s.get('mean_pct','-')} | {s.get('hit','-')} |")
    L += ["", "## caveats", "",
          "- today's universe only — delisted/withdrawn DRs absent (survivorship bias upward)",
          "- entries cluster across tickers during market dips — effective independent bets < n",
          "- close-only, zero cost — DR80 spread+fee ~0.3%/roundtrip or worse on thin names",
          "- pre-2025 levels are proportional splices, not baht-accurate; returns are exact (validated)",
          "- random-above control isolates dip-timing vs trend-filter — read the gap between the two controls",
          ""]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L))
    print("\n".join(L[:40]))
    print(f"... wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
