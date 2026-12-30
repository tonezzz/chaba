"""yahoo.py — shared Yahoo Finance HTTP primitives.

Transport + tiny helpers used by the fetchers in this package and
available to new trading scripts. Fetchers keep their own retry/cache
policies (bars.py chunk-skip semantics, vitseries.py TTL semantics) —
this module is the common floor, not a one-size-fits-all client.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart/"
TS_API = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/"
          "v1/finance/timeseries/")
QUOTE_SUMMARY = ("https://query2.finance.yahoo.com/v10/finance/"
                 "quoteSummary/")
USER_AGENT = "Mozilla/5.0"
REQUEST_SLEEP = 0.3
CHUNK_DAYS = 1826


def get_json(url: str, tries: int = 4,
             user_agent: str = USER_AGENT) -> dict:
    """GET url -> parsed JSON. 429 backs off harder; 400/404 -> {}.
    Raises RuntimeError after `tries` exhausted attempts."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": user_agent, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:
                time.sleep(4 * (attempt + 1))
                continue
            if e.code in (400, 404):
                return {}
            time.sleep(1.5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed {url[:100]}: {last}")


def iso(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def ts(s: str) -> int:
    return int(iso(s).timestamp())


def d(ts_: int) -> str:
    return datetime.fromtimestamp(ts_, tz=timezone.utc).strftime("%Y-%m-%d")


def safe_sym(sym: str) -> str:
    return "".join(c if c.isalnum() or c == "." else "_" for c in sym)


def cache_age_days(path: Path) -> float | None:
    try:
        return (time.time() - path.stat().st_mtime) / 86400.0
    except OSError:
        return None
