#!/usr/bin/env python3
"""settrade-intraday-accumulate.py — daily SETtrade intraday-chart harvest.

Card settrade-api-productize-recon-depth-moni-1a8efd, follow-up 2
(recon: docs/reports/settrade-api-recon-2026-12-30.md).

GET /marketdata/v14/016/intraday-chart/{SYM} returns the CURRENT session
as ~135 3-minute bars (09:15 pre-market skeleton -> close) plus the day
header (prevClose, last, high, low, spread). The endpoint keeps only
~today in memory — history beyond the ~28d 5m panel does not exist
server-side, so the only way to build it is poll + persist daily.

Each run fetches every watchlist symbol and writes an idempotent
per-day file (last write wins, safe to re-run):

  ~/set-eval/intraday/YYYY-MM-DD/<SYM>.json
  {"symbol","date","fetched_at","prevClose","last","high","low","spread",
   "bars":[{"t":"HH:MM:SS","v":price,"vol":volume,"dt":dataType},...]}

One post-close run per session captures the full day (the endpoint
returns cumulative session bars). Scheduled 16:40 ICT Mon-Fri via
settrade-intraday-accumulate.timer; --once for manual/verification.
If a post-close run ever returns a pre-market skeleton instead of the
session, move the calendar earlier — the bars themselves carry `t`
timestamps so partial days are still usable.

Usage:
  settrade-intraday-accumulate.py [--once] [--symbols A,B] [--out DIR]
Env: SETINTRADAY_SYMBOLS, SETINTRADAY_OUT_DIR,
     SETINTRADAY_OFF_FILE (~/.config/settrade-intraday-accumulate.off).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(os.environ.get("CHABA_REPO", Path.home() / "CascadeProjects/chaba"))
sys.path.insert(0, str(REPO / "scripts"))
from lib import settrade_api  # noqa: E402

ICT = timezone(timedelta(hours=7))
OUT_DIR = Path(os.environ.get("SETINTRADAY_OUT_DIR",
                              Path.home() / "set-eval" / "intraday"))
OFF_FILE = Path(os.environ.get(
    "SETINTRADAY_OFF_FILE",
    Path.home() / ".config/settrade-intraday-accumulate.off"))
DEFAULT_SYMBOLS = [
    "BANPU", "AEONTS", "BBL", "RCL", "SIRI", "SPALI", "TOP",
    "PTT", "PTTEP", "PTTGC", "KBANK",
]


def say(msg):
    print(f"{datetime.now(ICT):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def harvest_all(symbols, day_dir: Path, fetched_at: str,
                timeout: int) -> tuple[list, list]:
    """One bridge eval for all symbols; write per-day JSON per symbol."""
    data = settrade_api.intraday_charts(symbols, timeout=timeout) or {}
    ok, fail = [], []
    for sym in symbols:
        e = data.get(sym)
        if not isinstance(e, dict) or "error" in e or "bars" not in e:
            fail.append(sym)
            say(f"{sym}: FAILED {(e or {}).get('error', 'no data')}")
            continue
        doc = {
            "symbol": sym, "date": day_dir.name, "fetched_at": fetched_at,
            "instrumentId": e.get("instrumentId"),
            "prevClose": e.get("prevClose"), "last": e.get("last"),
            "high": e.get("high"), "low": e.get("low"),
            "spread": e.get("spread"), "minVolume": e.get("minVolume"),
            "maxVolume": e.get("maxVolume"), "time": e.get("time"),
            "bars": [{"t": b[0], "v": b[1], "vol": b[2], "dt": b[3]}
                     for b in (e.get("bars") or [])],
        }
        day_dir.mkdir(parents=True, exist_ok=True)
        (day_dir / f"{sym}.json").write_text(
            json.dumps(doc, ensure_ascii=False))
        ok.append({"symbol": sym, "bars": len(doc["bars"]),
                   "last": e.get("last")})
        say(f"{sym}: {len(doc['bars'])} bars last={e.get('last')}")
    return ok, fail


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true",
                    help="single harvest pass then exit")
    ap.add_argument("--symbols",
                    default=os.environ.get("SETINTRADAY_SYMBOLS",
                                           ",".join(DEFAULT_SYMBOLS)))
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--timeout", type=int, default=300,
                    help="bridge eval timeout seconds")
    a = ap.parse_args()

    if OFF_FILE.exists():
        say(f"off switch present: {OFF_FILE} — exiting")
        return 0

    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    day = datetime.now(ICT).strftime("%Y-%m-%d")
    day_dir = Path(a.out) / day
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    ok, fail = harvest_all(symbols, day_dir, fetched_at, a.timeout)
    say(f"done {day}: ok={len(ok)} fail={len(fail)} -> {day_dir}")
    return 1 if fail and not ok else 0


if __name__ == "__main__":
    sys.exit(main())
