#!/usr/bin/env python3
"""Settrade flow collector — biglot + short-sales daily snapshots, stdlib only.

Card OPS-3320 / KNB-3124 follow-up: forward-accumulate the two credential-free
settrade.com public feeds that are useful for the SET manipulation study:

  GET /api/set/biglot                      -> per-symbol block/big-lot trades
                                              for the latest session (~28 names)
  GET /api/set/shortsales/trading/list     -> per-symbol short-sale volume/value
                                              for the latest session (~200 names)

Both endpoints sit behind Incapsula on raw requests; a warmed cookie session
(GET https://www.settrade.com/ first) is enough — verified 2026-12-25. The
endpoints ignore pagination params and return the full day in one shot, so the
collector is one warmup + two GETs per run.

Neither feed has a date parameter (fromDate/toDate -> HTTP 400), so history is
forward-only: each run writes one dated JSONL file per feed and re-runs for the
same date are skipped unless --force.

Default output:
  experiments/gold-thb-usd-causality/data/settrade_flow/<feed>_<YYYY-MM-DD>.jsonl

Row schema (one JSON object per symbol per line):
  biglot:      {"feed","trade_date","fetched_at","symbol","volume","value","avg_price"}
  shortsales:  {"feed","trade_date","fetched_at","symbol","volume","value",
                "percent_volume","percent_value"}

Run after the 16:30 ICT SET close (job settrade-flow-collect, 17:45 ICT).
Research data collection only — no alerts or trading action.
"""
import argparse
import http.cookiejar
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUT = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "settrade_flow"

BASE = "https://www.settrade.com"
WARMUP_URL = BASE + "/"
FEEDS = {
    "biglot": BASE + "/api/set/biglot",
    "shortsales": BASE + "/api/set/shortsales/trading/list",
}
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
MAX_ATTEMPTS = 3
RETRY_SLEEP_S = 20


def make_opener() -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def get_json(opener, url: str) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json",
        "Referer": BASE + "/",
    })
    with opener.open(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def warm_session(opener) -> None:
    """Prime Incapsula cookies; tolerate the 302 the homepage returns."""
    req = urllib.request.Request(WARMUP_URL, headers={"User-Agent": UA})
    try:
        opener.open(req, timeout=30).read()
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303):
            raise


def fetch_feed(opener, feed: str) -> tuple[str, list[dict]]:
    """Return (trade_date, rows). Raises on transport/parse failure."""
    last_err = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            payload = get_json(opener, FEEDS[feed])
        except Exception as e:  # noqa: BLE001 - retry any transport/HTTP error
            last_err = e
            if attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_SLEEP_S)
                continue
            raise RuntimeError(f"{feed}: fetch failed after {MAX_ATTEMPTS} "
                               f"attempts: {e}") from e
        if feed == "biglot":
            date = payload.get("date", "")[:10]
            rows = payload.get("data") or []
        else:
            date = (payload.get("fromDate") or "")[:10]
            rows = payload.get("shortSales") or []
        if not date or not rows:
            raise RuntimeError(f"{feed}: empty payload keys={list(payload)}")
        return date, rows
    raise RuntimeError(f"{feed}: unreachable ({last_err})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true",
                    help="rewrite dated files even if they already exist")
    ap.add_argument("--feeds", nargs="+", choices=sorted(FEEDS),
                    default=sorted(FEEDS))
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    opener = make_opener()
    warm_session(opener)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    written = skipped = 0
    for feed in args.feeds:
        trade_date, rows = fetch_feed(opener, feed)
        path = args.out / f"{feed}_{trade_date}.jsonl"
        if path.exists() and not args.force:
            print(f"{feed}: {path.name} exists — skip (use --force to rewrite)")
            skipped += 1
            continue
        with path.open("w", encoding="utf-8") as fh:
            for r in rows:
                sym = r.get("symbol")
                if not sym:
                    continue
                if feed == "biglot":
                    rec = {"feed": feed, "trade_date": trade_date,
                           "fetched_at": fetched_at, "symbol": sym,
                           "volume": r.get("volume"),
                           "value": r.get("value"),
                           "avg_price": r.get("avgPrice")}
                else:
                    rec = {"feed": feed, "trade_date": trade_date,
                           "fetched_at": fetched_at, "symbol": sym,
                           "volume": r.get("volume"),
                           "value": r.get("value"),
                           "percent_volume": r.get("percentVolume"),
                           "percent_value": r.get("percentValue")}
                fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
        print(f"{feed}: {len(rows)} rows -> {path}")
        written += 1
    print(f"done: {written} written, {skipped} skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
