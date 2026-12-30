"""bars.py — daily OHLCV bars from the Yahoo chart API, disk-cached.

Verbatim extraction of the fetch layer from scripts/candle-backtest.py
(card OPS-3707): same endpoints, chunking, cache layout and
failed-chunk tolerance (pre-listing windows 400 are skipped). The
candlestick detectors/report stayed in candle-backtest.py.
"""
from __future__ import annotations

import json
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
DEFAULT_CACHE_DIR = (Path(__file__).resolve().parents[3]
                     / "data" / "candle-backtest")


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
               cache_dir: Path | None = DEFAULT_CACHE_DIR,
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
