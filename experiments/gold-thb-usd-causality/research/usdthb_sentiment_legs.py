#!/usr/bin/env python3
"""Per-leg news-sentiment attribution for USD/THB step legs.

Ported from the 2026-12-19 scratch run (.dispatch-scratch/
usdthb_sentiment_legs.py on tony-macbook; card
land-usdthb-sentiment-legs-py-per-leg-se-769d7b, ref OPS-2678) so the
sentiment<->leg join is repeatable. First-run verdict: the GDELT thb
construct is too weak for leg attribution (per-leg sent_mean ~0,
lagged daily corr ~-0.02) — consistent with the OPS-2456 context-only
verdict. The live lexicon series (news_sentiment_thb.csv) needs ~30d
of history before the re-test is meaningful (~2027-01); when it has
it, this script is the one command.

CONSTRUCT SEAM — never mix the two sentiment series:

  news_sentiment_thb_hist.csv  GDELT thb-tone backfill
    (2021-01-01 -> , source=gdelt_timeline, built by
    research/gdelt_build_hist.py). CONTEXT-ONLY per OPS-2456: coarse
    daily tone, not the live scorer. All leg/regime/corr stats below
    are on THIS construct unless a block says otherwise.
  news_sentiment_thb.csv       live lexicon collector
    (news_sentiment.py, Google News en+th, trailing 120h window,
    started 2026-12-13). DIFFERENT construct — reported in its own
    table/corr block, never averaged with hist.

Sign convention: sentiment +1 = bullish THB = USD/THB FALLS. A leg is
'up' when USD/THB rises = baht weakening = sentiment-bearish expected.
'DIV' = price and sentiment moved the same USD/THB direction (news
contradicts the move); the OPS-2456 eval found THB divergence tends
to resolve toward sentiment.

Inputs (canonical data/ dir — gitignored, lives on the job host /
data-tier mirror):
  usd_thb.csv                  daily USD->THB OHLC (collect.py, Yahoo
                               THB=X + FRED recon; see data/SEAM.md
                               for the FX dating seam)
  news_sentiment_thb_hist.csv  GDELT construct (context-only)
  news_sentiment_thb.csv       live lexicon construct

Usage (on tony-dell, lab venv):
  .venv/bin/python research/usdthb_sentiment_legs.py
  .venv/bin/python research/usdthb_sentiment_legs.py --data /path/to/data
  .venv/bin/python research/usdthb_sentiment_legs.py --fresh   # top up
      # prices from Yahoo THB=X beyond the csv's last date — only when
      # running ahead of collect.py; the partial daily bar carries a
      # UTC date label that can duplicate the last session (SEAM.md).
"""
import argparse
import csv
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data"

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# Regime windows from the 2026-12-19 binary-segmentation run
# (.dispatch-scratch/usdthb_context.py, min_len=120d on log price).
# Fixed on purpose: re-deriving on each run would let new data move
# historical boundaries and break comparability with the scratch run.
REGIMES = [
    ("2019-01-16", "2021-07-16"),
    ("2021-07-19", "2022-04-25"),
    ("2022-04-26", "2025-04-10"),
    ("2025-04-11", "2026-12-13"),
]


def yahoo_daily(symbol, days):
    p1 = int(datetime.now(timezone.utc).timestamp() - days * 86400)
    p2 = int(time.time()) + 86400
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + f"?interval=1d&period1={p1}&period2={p2}")
    res = json.load(urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=30))["chart"]["result"][0]
    return {datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"): float(c)
            for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
            if c is not None}


def load_prices(data, fresh):
    px = {}
    with open(data / "usd_thb.csv") as f:
        for r in csv.DictReader(f):
            px[r["date"]] = float(r["close"])
    last = max(px)
    added = []
    if fresh:
        gap = (date.today() - date.fromisoformat(last)).days + 10
        for d, c in yahoo_daily("THB=X", gap).items():
            if d > last:
                px[d] = c
                added.append(d)
    dates = sorted(px)
    return dates, [px[d] for d in dates], last, added


def load_sentiment(data):
    """Return (hist, live) as date-indexed score Series. NEVER combined."""
    hist = pd.read_csv(data / "news_sentiment_thb_hist.csv",
                       parse_dates=["date"])
    hist = hist[hist["n_headlines"].fillna(0) > 0].set_index("date")["score"]
    live_path = data / "news_sentiment_thb.csv"
    if live_path.exists():
        live = pd.read_csv(live_path, parse_dates=["date"])
        live = live.set_index("date")["score"]
    else:
        live = pd.Series(dtype=float)
    return hist, live


def sent_mean(series, d0, d1):
    w = series[(series.index >= d0) & (series.index <= d1)]
    if len(w) == 0:
        return np.nan, 0
    return float(w.mean()), len(w)


def sent_delta(series, d0, d1):
    """Sentiment delta over a leg: mean of last third minus first third."""
    w = series[(series.index >= pd.Timestamp(d0)) & (series.index <= pd.Timestamp(d1))]
    if len(w) < 6:
        return np.nan
    k = len(w) // 3
    return float(w.iloc[-k:].mean() - w.iloc[:k].mean())


def zigzag(prices, dates, thresh):
    piv = [(0, dates[0], prices[0])]
    trend = 0
    ext_i, ext_p = 0, prices[0]
    for i in range(1, len(prices)):
        p = prices[i]
        if trend >= 0:
            if p > ext_p:
                ext_i, ext_p = i, p
            if p <= ext_p * (1 - thresh):
                piv.append((ext_i, dates[ext_i], ext_p))
                trend = -1
                ext_i, ext_p = i, p
        else:
            if p < ext_p:
                ext_i, ext_p = i, p
            if p >= ext_p * (1 + thresh):
                piv.append((ext_i, dates[ext_i], ext_p))
                trend = 1
                ext_i, ext_p = i, p
    piv.append((len(prices) - 1, dates[-1], prices[-1]))
    return piv


def leg_stats(d0, d1, p0, p1, series):
    """(chg%, sent_mean, sent_d, n) for one leg on ONE construct."""
    thb_chg = (p1 / p0 - 1) * 100
    s0, n0 = sent_mean(series, pd.Timestamp(d0), pd.Timestamp(d1))
    sd = sent_delta(series, d0, d1)
    return thb_chg, s0, sd, n0


def div_flag(thb_chg, s0):
    """True when price and sentiment imply the same USD/THB direction."""
    if not np.isfinite(s0) or s0 == 0:
        return None
    return bool((s0 > 0 and thb_chg > 0) or (s0 < 0 and thb_chg < 0))


def corr_block(name, series, ret):
    """Lagged daily corr of sentiment vs USD/THB log returns, one construct."""
    al = series.reindex(ret.index, method="ffill")
    m = al.notna() & ret.notna()
    print(f"=== daily corr ({name} vs USD/THB log ret, n={int(m.sum())}) ===")
    if m.sum() <= 100:
        print(f"  insufficient overlap (n={int(m.sum())} <= 100) — "
              f"re-test when the {name} series matures")
        return
    for lag in (-2, -1, 0, 1, 2):
        s = al.shift(lag)
        mm = m & s.notna()
        if mm.sum() > 100:
            print(f"  lag {lag:+d}: corr={np.corrcoef(ret[mm], s[mm])[0, 1]:+.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DEFAULT_DATA),
                    help="canonical data dir (default: experiment data/)")
    ap.add_argument("--since", default="2024-06-01",
                    help="only print legs starting on/after this date")
    ap.add_argument("--thresh", type=float, default=0.02,
                    help="zigzag reversal threshold (default 0.02 = 2%%)")
    ap.add_argument("--fresh", action="store_true",
                    help="top up usd_thb.csv from Yahoo THB=X (ahead of "
                         "collect.py only — see docstring/SEAM.md caveat)")
    a = ap.parse_args()
    data = Path(a.data)

    dates, prices, last_csv, added = load_prices(data, a.fresh)
    prices = np.array(prices)
    if a.fresh and added:
        print(f"usd_thb: csv ends {last_csv}, --fresh added {len(added)} "
              f"-> {max(added)}")

    hist, live = load_sentiment(data)
    if len(hist) == 0:
        sys.exit("news_sentiment_thb_hist.csv has no rows with n_headlines>0")
    print(f"hist coverage {hist.index[0].date()}..{hist.index[-1].date()} "
          f"n={len(hist)}  (GDELT construct — context-only per OPS-2456)")
    if len(live):
        print(f"live coverage {live.index[0].date()}..{live.index[-1].date()} "
              f"n={len(live)}  (LEXICON construct — separate, never mixed)")
    else:
        print("live coverage: none  (LEXICON construct — separate, never mixed)")

    # ---- 2% zigzag legs ----
    piv = zigzag(prices, dates, a.thresh)
    print(f"\n=== legs since {a.since} with GDELT thb sentiment (hist construct) ===")
    print(f"{'leg':36} {'THB%':>7} {'sent_mean':>9} {'sent_d':>7} {'n':>4} {'div?':>5}")
    legs = []
    for (i0, d0, p0), (i1, d1, p1) in zip(piv, piv[1:]):
        if d0 < a.since:
            continue
        chg, s0, sd, n0 = leg_stats(d0, d1, p0, p1, hist)
        div = div_flag(chg, s0)
        aligned = (np.sign(chg) == -np.sign(s0)
                   if np.isfinite(s0) and s0 != 0 else None)
        legs.append((d0, d1, p0, p1))
        print(f"{d0}->{d1} {p0:.2f}->{p1:.2f} {chg:+7.2f} "
              f"{s0 if np.isfinite(s0) else float('nan'):+9.3f} "
              f"{sd:+7.3f} {n0:4d} {'DIV' if div else ('ok' if aligned else '--')}")

    # ---- live lexicon construct: separate table, only legs it overlaps ----
    print("\n=== same legs, LIVE lexicon construct (separate — never mixed) ===")
    if len(live):
        print(f"{'leg':36} {'THB%':>7} {'sent_mean':>9} {'sent_d':>7} {'n':>4}")
        any_row = False
        for d0, d1, p0, p1 in legs:
            chg, s0, sd, n0 = leg_stats(d0, d1, p0, p1, live)
            if n0 == 0:
                continue
            any_row = True
            print(f"{d0}->{d1} {p0:.2f}->{p1:.2f} {chg:+7.2f} "
                  f"{s0:+9.3f} {sd:+7.3f} {n0:4d}")
        if not any_row:
            print("  (no leg window overlaps live coverage yet)")

    # ---- regime rollup (GDELT hist only; live can't cover multi-year regimes) ----
    print("\n=== regime sentiment (GDELT hist) ===")
    for ra, rb in REGIMES:
        s, n = sent_mean(hist, pd.Timestamp(ra), pd.Timestamp(rb))
        w = hist[(hist.index >= ra) & (hist.index <= rb)]
        print(f"  {ra}..{rb}: sent_mean={s:+.3f} sd={w.std():.3f} n={n} "
              f"min={w.min():+.3f} max={w.max():+.3f}")

    # ---- lagged daily corr, per construct ----
    ret = pd.Series({d: math.log(prices[i] / prices[i - 1])
                     for i, d in enumerate(dates) if i > 0})
    corr_block("GDELT thb sent", hist, ret)
    corr_block("live lexicon sent", live, ret)

    # ---- news VOLUME around pivots (GDELT n_headlines; live too thin) ----
    print("\n=== news volume (n_headlines, 5d trailing sum) around recent pivots ===")
    hist2 = pd.read_csv(data / "news_sentiment_thb_hist.csv",
                        parse_dates=["date"]).set_index("date")
    vol = hist2["n_headlines"].rolling(5, min_periods=1).sum()
    vol_mu, vol_sd = vol.mean(), vol.std()
    print(f"vol baseline mean={vol_mu:.0f} sd={vol_sd:.0f}")
    px_map = dict(zip(dates, prices))
    recent = [((i0, d0, p0), (i1, d1, p1))
              for (i0, d0, p0), (i1, d1, p1) in zip(piv, piv[1:])][-14:]
    for (i0, d0, p0), (i1, d1, p1) in recent:
        if d0 < "2025-06-01":
            continue
        v = vol.asof(pd.Timestamp(d0))
        z = (v - vol_mu) / vol_sd if vol_sd else 0
        print(f"  pivot {d0} px={p0:.2f} -> leg to {d1} {p1:.2f}: "
              f"vol5d={v:.0f} z={z:+.1f}")
    print("\ntop-15 thb news-volume days:")
    for d, v in vol.sort_values(ascending=False).head(15).items():
        print(f"  {d.date()} vol5d={v:.0f} thb={px_map.get(d.strftime('%Y-%m-%d'))}")


if __name__ == "__main__":
    main()
