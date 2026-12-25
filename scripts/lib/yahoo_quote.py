#!/usr/bin/env python3
"""yahoo_quote.py — last-price lookup for SET/Yahoo symbols (stdlib only).

Used as the no-login mark fallback for the SET book: when the SETtrade
WMA feed (set_positions_aihub.json) and the daily screen marks
(set_positions_live.json px_src="screen-eod") don't cover a ticker,
quote <SYM>.BK on Yahoo's chart API (~15-30min delayed during SET
hours, last close otherwise).

  last_price("BANPU") -> {"px": 12.1, "ts": "...Z", "src": "yahoo-bk"}
                        or None on transport/parse failure.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-portfolio"}


def _to_bk(ticker: str) -> str:
    t = ticker.strip().upper()
    return t if "." in t else f"{t}.BK"


def last_price(ticker: str, timeout: int = 15):
    """Return {"px","ts","src"} or None. Never raises."""
    sym = _to_bk(ticker)
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(sym)}?interval=5m&range=1d")
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
        res = (d.get("chart") or {}).get("result") or []
        if not res:
            return None
        r0 = res[0]
        q = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
        ts, closes = r0.get("timestamp") or [], q.get("close") or []
        for i in range(len(ts) - 1, -1, -1):
            if i < len(closes) and closes[i] is not None:
                return {"px": float(closes[i]),
                        "ts": datetime.fromtimestamp(
                            ts[i], timezone.utc).isoformat(),
                        "src": "yahoo-bk"}
        meta = r0.get("meta") or {}
        px, t = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
        if px is not None and t is not None:
            return {"px": float(px),
                    "ts": datetime.fromtimestamp(
                        t, timezone.utc).isoformat(),
                    "src": "yahoo-bk"}
    except Exception:
        return None
    return None
