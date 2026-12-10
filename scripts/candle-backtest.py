#!/usr/bin/env python3
"""candle-backtest.py — candlestick pattern backtester (stdlib only).

Fact-checks candlestick "cheat sheet" pattern labels against historical
daily OHLCV. Bars come from the Yahoo chart API fetched in chunked
period1/period2 windows (``range=max&interval=1d`` silently returns
~monthly samples) and are cached as JSON under ``data/candle-backtest/``
(gitignored).

For each of 14 standard patterns (Nison taxonomy, simplified textbook
rules) it measures the forward return at +5/+10/+20 trading days,
compares it against the all-days baseline (edge = signal mean −
baseline mean), and reports a Welch two-sample t-stat. Reversal
patterns require a 10-day momentum trend in the opposite direction;
regime is split at the 200-day SMA.

Origin: one-off analysis 2026-12-08 (lesson-552bed5c398b) — of 14
patterns only Evening Star had a real edge; Shooting Star / Dark Cloud
Cover / Bearish Engulfing were significantly anti-predictive. This is
the cleaned-up repo version of ``/tmp/candle-backtest/backtest.py``
(originally on tony-macbook, which was offline at promotion time — the
methodology below is reconstructed from the lesson, not the source).

Caveats carried over from the original run: simplified definitions (not
Bulkowski-exact), overlapping signals inflate n so |t| is optimistic,
Yahoo .BK data is unadjusted for splits/dividends, and the universe is
survivorship-biased toward currently-listed liquid names.

Usage:
    candle-backtest.py                          # default universe, cache
    candle-backtest.py --refresh                # refetch all bars
    candle-backtest.py --tickers PTT.BK,SPY --start 2015-01-01
    candle-backtest.py --horizons 5,10,20 --json report.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart/"
USER_AGENT = "chaba-candle-backtest/1.0"
CHUNK_DAYS = 1826          # ~5y per request; range=max downsamples to monthly
TREND_LOOKBACK = 10        # days of momentum required to establish trend
REGIME_SMA = 200           # regime split window
CACHE_DIR = (Path(__file__).resolve().parents[1]
             / "data" / "candle-backtest")
DEFAULT_START = "2000-01-01"
HORIZONS = (5, 10, 20)

# 12 SET + 8 US names — the universe from the 2026-12-08 fact-check.
DEFAULT_TICKERS = [
    "PTT.BK", "AOT.BK", "KBANK.BK", "DELTA.BK", "CPALL.BK", "ADVANC.BK",
    "CPN.BK", "HMPRO.BK", "BBL.BK", "KTB.BK", "PTTGC.BK", "TOA.BK",
    "SPY", "QQQ", "AAPL", "MSFT", "NVDA", "JNJ", "XOM", "JPM",
]

# Simplified textbook thresholds (fractions of the candle's own range).
LONG_BODY = 0.5    # real body covers >=50% of range
SMALL_BODY = 0.3   # real body covers <=30% of range
SHADOW_RATIO = 2.0  # shadow >= 2x body
TICK_TOL = 0.001   # tweezer equal-high/low tolerance (0.1% of price)


class Bar(NamedTuple):
    t: int    # unix seconds
    o: float
    h: float
    l: float
    c: float
    v: float


class FetchError(RuntimeError):
    pass


# ---------------------------------------------------------------- fetch --

def _iso_to_ts(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(
        tzinfo=timezone.utc).timestamp())


def _chart_url(symbol: str, p1: int, p2: int) -> str:
    return (CHART_API + urllib.parse.quote(symbol, safe="")
            + f"?period1={p1}&period2={p2}&interval=1d")


def _fetch_chunk(symbol: str, p1: int, p2: int, retries: int = 3) -> list[Bar]:
    url = _chart_url(symbol, p1, p2)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = json.load(r)
            chart = payload.get("chart") or {}
            if chart.get("error"):
                raise FetchError(f"{symbol}: {chart['error']}")
            result = (chart.get("result") or [None])[0]
            if not result:
                return []
            ts = result.get("timestamp") or []
            quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
            bars = []
            for i, t in enumerate(ts):
                o = quote.get("open", [None] * len(ts))[i]
                h = quote.get("high", [None] * len(ts))[i]
                l = quote.get("low", [None] * len(ts))[i]
                c = quote.get("close", [None] * len(ts))[i]
                v = quote.get("volume", [None] * len(ts))[i]
                if None in (o, h, l, c):
                    continue
                bars.append(Bar(int(t), float(o), float(h), float(l),
                                float(c), float(v or 0)))
            return bars
        except Exception as e:  # noqa: BLE001 — retry then surface
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise FetchError(f"{symbol} [{p1},{p2}]: {last}")


def _cache_path(cache_dir: Path, symbol: str) -> Path:
    return cache_dir / (urllib.parse.quote(symbol, safe="") + ".json")


def _load_cache(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _cache_covers(meta: dict, start_ts: int, end_ts: int) -> bool:
    bars = meta.get("bars") or []
    if not bars:
        return False
    try:
        cached_start = _iso_to_ts(meta.get("start") or "")
    except (TypeError, ValueError):
        cached_start = bars[0][0]
    # Cache is fresh enough if it reaches within ~10 days of `end`
    # (covers weekends/holidays) and was fetched from at/before `start`.
    return (cached_start <= start_ts
            and bars[-1][0] >= end_ts - 10 * 86400)


def fetch_bars(symbol: str, start: str, end: str,
               cache_dir: Path | None = CACHE_DIR,
               refresh: bool = False) -> list[Bar]:
    """Daily bars for `symbol` in [start, end], cached per symbol."""
    start_ts, end_ts = _iso_to_ts(start), _iso_to_ts(end)
    path = _cache_path(cache_dir, symbol) if cache_dir else None
    if path and not refresh:
        meta = _load_cache(path)
        if meta and meta.get("symbol") == symbol and _cache_covers(
                meta, start_ts, end_ts):
            return [Bar(*b) for b in meta["bars"]]

    merged: dict[int, Bar] = {}
    failed_chunks = 0
    total_chunks = 0
    p1 = start_ts
    while p1 < end_ts:
        p2 = min(p1 + CHUNK_DAYS * 86400, end_ts)
        total_chunks += 1
        try:
            for b in _fetch_chunk(symbol, p1, p2):
                merged[b.t] = b
        except FetchError:
            # Yahoo 400s on windows entirely before a symbol's first
            # trading day (e.g. PTTGC.BK pre-2007) — skip and continue;
            # if every chunk fails the symbol is bad and we error out.
            failed_chunks += 1
        p1 = p2
        time.sleep(0.4)

    if not merged:
        raise FetchError(f"{symbol}: no daily bars in [{start}, {end}]")
    if failed_chunks:
        print(f"warn: {symbol}: {failed_chunks}/{total_chunks} chunks "
              f"failed (pre-listing windows are expected)",
              file=sys.stderr)
    bars = [merged[t] for t in sorted(merged)]
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "symbol": symbol, "start": start, "end": end,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "bars": [list(b) for b in bars],
        }))
    return bars


# ------------------------------------------------------------- patterns --

def _abody(b: Bar) -> float:
    return abs(b.c - b.o)


def _rng(b: Bar) -> float:
    return b.h - b.l


def _upper(b: Bar) -> float:
    return b.h - max(b.o, b.c)


def _lower(b: Bar) -> float:
    return min(b.o, b.c) - b.l


def _mid_body(b: Bar) -> float:
    return (b.o + b.c) / 2.0


def _trend(bars: list[Bar], i: int) -> float:
    """10-day momentum; 0 when history is too short."""
    if i < TREND_LOOKBACK:
        return 0.0
    prev = bars[i - TREND_LOOKBACK].c
    return bars[i].c / prev - 1.0 if prev else 0.0


def _sma(bars: list[Bar], i: int, window: int) -> float | None:
    if i + 1 < window:
        return None
    return sum(b.c for b in bars[i + 1 - window:i + 1]) / window


def _hammer_shape(b: Bar) -> bool:
    r = _rng(b)
    if r <= 0:
        return False
    body = _abody(b)
    return (_lower(b) >= SHADOW_RATIO * body
            and _upper(b) <= body)


def _shaved_head_shape(b: Bar) -> bool:
    """Small body near the bottom with a long upper shadow."""
    r = _rng(b)
    if r <= 0:
        return False
    body = _abody(b)
    return (_upper(b) >= SHADOW_RATIO * body
            and _lower(b) <= body)


def _long_body(b: Bar, bull: bool | None = None) -> bool:
    r = _rng(b)
    if r <= 0:
        return False
    if bull is True and not b.c > b.o:
        return False
    if bull is False and not b.c < b.o:
        return False
    return _abody(b) >= LONG_BODY * r


def _small_body(b: Bar) -> bool:
    r = _rng(b)
    return r > 0 and _abody(b) <= SMALL_BODY * r


# name -> (label direction, detector); direction is +1 for patterns the
# cheat sheets label bullish, -1 for bearish — reported so consumers can
# flag anti-predictive results (edge sign opposing the label).
def _detectors() -> dict[str, tuple[int, "callable"]]:
    def engulf(bars, i, bull: bool):
        p, c = bars[i - 1], bars[i]
        if bull:
            return (p.c < p.o and c.c > c.o
                    and c.o <= p.c and c.c >= p.o)
        return (p.c > p.o and c.c < c.o
                and c.o >= p.c and c.c <= p.o)

    def star(bars, i, morning: bool):
        b2, b1, c = bars[i - 2], bars[i - 1], bars[i]
        if morning:
            return (_long_body(b2, bull=False) and _small_body(b1)
                    and _long_body(c, bull=True)
                    and b1.c < _mid_body(b2)
                    and c.c > _mid_body(b2))
        return (_long_body(b2, bull=True) and _small_body(b1)
                and _long_body(c, bull=False)
                and b1.c > _mid_body(b2)
                and c.c < _mid_body(b2))

    def piercing(bars, i, bull: bool):
        p, c = bars[i - 1], bars[i]
        mid = _mid_body(p)
        if bull:
            return (p.c < p.o and c.c > c.o and c.o < p.c
                    and mid < c.c < p.o)
        return (p.c > p.o and c.c < c.o and c.o > p.c
                and p.o < c.c < mid)

    def tweezer(bars, i, bottom: bool):
        p, c = bars[i - 1], bars[i]
        tol = TICK_TOL * c.l if bottom else TICK_TOL * c.h
        if bottom:
            return (abs(c.l - p.l) <= tol and c.c > c.o)
        return (abs(c.h - p.h) <= tol and c.c < c.o)

    def soldiers(bars, i, white: bool):
        bs = bars[i - 2:i + 1]
        bull = white
        if any((b.c > b.o) != bull for b in bs):
            return False
        if any(not _long_body(b, bull=bull) for b in bs):
            return False
        closes = [b.c for b in bs]
        if white:
            if not (closes[0] < closes[1] < closes[2]):
                return False
        elif not (closes[0] > closes[1] > closes[2]):
            return False
        for j in (1, 2):
            prev, cur = bs[j - 1], bs[j]
            lo, hi = min(prev.o, prev.c), max(prev.o, prev.c)
            if not (lo <= cur.o <= hi):
                return False
        return True

    D = {
        # bullish reversals — require prior downtrend (trend < 0)
        "hammer":            (+1, lambda b, i: _hammer_shape(b[i])),
        "bullish_engulfing": (+1, lambda b, i: engulf(b, i, True)),
        "morning_star":      (+1, lambda b, i: star(b, i, True)),
        "piercing":          (+1, lambda b, i: piercing(b, i, True)),
        "tweezer_bottom":    (+1, lambda b, i: tweezer(b, i, True)),
        "inverted_hammer":   (+1, lambda b, i: _shaved_head_shape(b[i])),
        "three_white_soldiers": (+1, lambda b, i: soldiers(b, i, True)),
        # bearish reversals — require prior uptrend (trend > 0)
        "shooting_star":     (-1, lambda b, i: _shaved_head_shape(b[i])),
        "dark_cloud_cover":  (-1, lambda b, i: piercing(b, i, False)),
        "bearish_engulfing": (-1, lambda b, i: engulf(b, i, False)),
        "evening_star":      (-1, lambda b, i: star(b, i, False)),
        "hanging_man":       (-1, lambda b, i: _hammer_shape(b[i])),
        "tweezer_top":       (-1, lambda b, i: tweezer(b, i, False)),
        "three_black_crows": (-1, lambda b, i: soldiers(b, i, False)),
    }
    return D


def detect(bars: list[Bar]) -> dict[str, list[int]]:
    """Map pattern name -> sorted bar indices where it fired."""
    dets = _detectors()
    out = {name: [] for name in dets}
    for i in range(len(bars)):
        tr = _trend(bars, i)
        for name, (direction, fn) in dets.items():
            need = i >= (2 if name in
                         {"morning_star", "evening_star",
                          "three_white_soldiers", "three_black_crows"}
                         else 1)
            if i < need or tr == 0.0:
                continue
            if (direction > 0 and tr >= 0) or (direction < 0 and tr <= 0):
                continue
            try:
                if fn(bars, i):
                    out[name].append(i)
            except (IndexError, ZeroDivisionError):
                continue
    return out


# ---------------------------------------------------------------- stats --

def forward_returns(bars: list[Bar],
                    horizons: tuple[int, ...] = HORIZONS
                    ) -> list[dict[int, float]]:
    """rows[i][h] = close[i+h]/close[i]-1 when i+h is in range."""
    n = len(bars)
    rows = []
    for i in range(n):
        row = {}
        for h in horizons:
            if i + h < n:
                row[h] = bars[i + h].c / bars[i].c - 1.0
        rows.append(row)
    return rows


def welch(sample: list[float], baseline: list[float]
          ) -> tuple[float, float]:
    """(edge, t) for mean(sample)-mean(baseline), Welch two-sample."""
    n1, n2 = len(sample), len(baseline)
    if n1 < 2 or n2 < 2:
        return (float("nan"), float("nan"))
    m1 = sum(sample) / n1
    m2 = sum(baseline) / n2
    v1 = sum((x - m1) ** 2 for x in sample) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in baseline) / (n2 - 1)
    se = math.sqrt(v1 / n1 + v2 / n2)
    if se == 0:
        return (m1 - m2, 0.0)
    return (m1 - m2, (m1 - m2) / se)


def _regime(bars: list[Bar], i: int, sma_window: int) -> str | None:
    sma = _sma(bars, i, sma_window)
    if sma is None:
        return None
    return "bull" if bars[i].c > sma else "bear"


def build_report(series: dict[str, list[Bar]],
                 horizons: tuple[int, ...] = HORIZONS,
                 sma_window: int = REGIME_SMA
                 ) -> dict:
    """series: symbol -> bars. Returns the full stats structure."""
    dets = _detectors()
    signals: dict[str, list[tuple[str, int]]] = {name: [] for name in dets}
    per_symbol_rows: dict[str, list[dict[int, float]]] = {}
    regimes: dict[str, dict[str, str | None]] = {}

    for sym, bars in series.items():
        rows = forward_returns(bars, horizons)
        per_symbol_rows[sym] = rows
        regimes[sym] = {str(i): _regime(bars, i, sma_window)
                        for i in range(len(bars))}
        for name, idxs in detect(bars).items():
            signals[name].extend((sym, i) for i in idxs)

    # pooled baselines per horizon (and per regime), computed once
    baselines: dict[tuple[int, str | None], list[float]] = {}
    for h in horizons:
        for reg in (None, "bull", "bear"):
            vals = []
            for sym, rows in per_symbol_rows.items():
                regmap = regimes[sym]
                for i, row in enumerate(rows):
                    if h not in row:
                        continue
                    if reg is not None and regmap[str(i)] != reg:
                        continue
                    vals.append(row[h])
            baselines[(h, reg)] = vals

    patterns = {}
    for name, hits in signals.items():
        entry = {"direction": dets[name][0], "hits": len(hits),
                 "horizons": {}, "regimes": {}}
        for h in horizons:
            sample = [per_symbol_rows[s][i][h]
                      for s, i in hits if h in per_symbol_rows[s][i]]
            base = baselines[(h, None)]
            edge, t = welch(sample, base)
            entry["horizons"][str(h)] = {
                "n": len(sample), "edge": edge, "t": t,
                "mean": (sum(sample) / len(sample)) if sample else None,
                "baseline": (sum(base) / len(base)) if base else None,
            }
            for reg in ("bull", "bear"):
                rsample = [per_symbol_rows[s][i][h]
                           for s, i in hits
                           if h in per_symbol_rows[s][i]
                           and regimes[s][str(i)] == reg]
                redge, rt = welch(rsample, baselines[(h, reg)])
                entry["regimes"].setdefault(reg, {})[str(h)] = {
                    "n": len(rsample), "edge": redge, "t": rt}
        patterns[name] = entry

    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "horizons": list(horizons), "symbols": sorted(series),
            "patterns": patterns}


# --------------------------------------------------------------- report --

def _pct(x: float) -> str:
    return f"{x * 100:+.2f}%" if x == x else "  n/a "


def _t(x: float) -> str:
    return f"{x:+.1f}" if x == x else "n/a"


def render_text(report: dict) -> str:
    horizons = [int(h) for h in report["horizons"]]
    pats = report["patterns"]
    lines = []
    hdr = f"{'pattern':<22}{'n':>6}" + "".join(
        f"{('+' + str(h) + 'd edge (t)'):>18}" for h in horizons)
    lines.append(hdr)
    lines.append("-" * len(hdr))
    for name in sorted(pats, key=lambda k: -pats[k]["hits"]):
        p = pats[name]
        cells = []
        for h in horizons:
            hh = p["horizons"][str(h)]
            cells.append(f"{_pct(hh['edge'])} ({_t(hh['t'])})".rjust(18))
        lines.append(f"{name:<22}{p['hits']:>6}" + "".join(cells))

    # regime split at the middle horizon (the lesson's headline metric)
    mid = horizons[len(horizons) // 2]
    lines.append("")
    lines.append(f"Regime split @ +{mid}d (edge vs same-regime baseline, t):")
    rhdr = f"{'pattern':<22}{'bull n':>7}{'bull edge (t)':>18}" \
           f"{'bear n':>7}{'bear edge (t)':>18}"
    lines.append(rhdr)
    lines.append("-" * len(rhdr))
    for name in sorted(pats, key=lambda k: -pats[k]["hits"]):
        p = pats[name]
        b = p["regimes"].get("bull", {}).get(str(mid), {})
        r = p["regimes"].get("bear", {}).get(str(mid), {})
        lines.append(
            f"{name:<22}{b.get('n', 0):>7}"
            f"{(_pct(b.get('edge', float('nan'))) + ' (' + _t(b.get('t', float('nan'))) + ')'):>18}"
            f"{r.get('n', 0):>7}"
            f"{(_pct(r.get('edge', float('nan'))) + ' (' + _t(r.get('t', float('nan'))) + ')'):>18}")

    # anti-predictive flags at the headline horizon: edge sign opposes
    # the sheet's label with |t| >= 2
    anti = []
    for name in sorted(pats, key=lambda k: -pats[k]["hits"]):
        p = pats[name]
        hh = p["horizons"].get(str(mid), {})
        edge, t = hh.get("edge", float("nan")), hh.get("t", float("nan"))
        if edge == edge and t == t and abs(t) >= 2 \
                and edge * p["direction"] < 0:
            anti.append(f"{name} ({_pct(edge)}, t={_t(t)})")
    if anti:
        lines.append("")
        lines.append(f"Anti-predictive @ +{mid}d (|t|>=2, edge opposes "
                     f"label): " + ", ".join(anti))
    return "\n".join(lines)


# ------------------------------------------------------------------ cli --

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Candlestick pattern backtester (stdlib only).")
    ap.add_argument("--tickers", default=",".join(DEFAULT_TICKERS),
                    help="comma-separated Yahoo symbols "
                         "(default: 12 SET .BK + 8 US large caps)")
    ap.add_argument("--start", default=DEFAULT_START,
                    help=f"YYYY-MM-DD (default {DEFAULT_START})")
    ap.add_argument("--end", default=None,
                    help="YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--horizons", default=",".join(map(str, HORIZONS)),
                    help="comma-separated forward-return horizons in "
                         "trading days (default 5,10,20)")
    ap.add_argument("--sma", type=int, default=REGIME_SMA,
                    help="regime-split SMA window (default 200)")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore bar cache and refetch")
    ap.add_argument("--cache-dir", default=str(CACHE_DIR),
                    help="bar cache dir (default data/candle-backtest)")
    ap.add_argument("--json", default=None,
                    help="also write the full report as JSON")
    args = ap.parse_args(argv)

    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    end = args.end or datetime.now(timezone.utc).date().isoformat()
    horizons = tuple(int(h) for h in args.horizons.split(",") if h.strip())
    cache_dir = Path(args.cache_dir) if args.cache_dir else None

    series: dict[str, list[Bar]] = {}
    for sym in tickers:
        try:
            bars = fetch_bars(sym, args.start, end, cache_dir, args.refresh)
        except FetchError as e:
            print(f"warn: {e}", file=sys.stderr)
            continue
        if len(bars) < args.sma + max(horizons) + TREND_LOOKBACK:
            print(f"warn: {sym}: only {len(bars)} bars — skipped",
                  file=sys.stderr)
            continue
        series[sym] = bars
        print(f"{sym}: {len(bars)} bars "
              f"({datetime.fromtimestamp(bars[0].t, timezone.utc):%Y-%m-%d}"
              f"..{datetime.fromtimestamp(bars[-1].t, timezone.utc):%Y-%m-%d})",
              file=sys.stderr)

    if not series:
        print("no data fetched", file=sys.stderr)
        return 1

    report = build_report(series, horizons, sma_window=args.sma)
    print(render_text(report))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
