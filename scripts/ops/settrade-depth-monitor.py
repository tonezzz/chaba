#!/usr/bin/env python3
"""settrade-depth-monitor.py — in-session SETtrade top-of-book poller.

Card settrade-api-productize-recon-depth-moni-1a8efd, follow-up 1
(recon: docs/reports/settrade-api-recon-2026-12-30.md).

Polls POST /marketdata/v14/016/snapshot for the watchlist every
--interval seconds (default 90, spec band 60-120s) across the SET
session window (default 09:30-16:50 ICT, Mon-Fri — covers the pre-open
auction, continuous session and closing auction) via
scripts/lib/settrade_api.py, and appends one compact JSON line per poll:

  ~/set-eval/depth/YYYY-MM-DD/depth.jsonl
  {"t":"...Z","BANPU":{"last":..,"bid":..,"bidV":..,"ask":..,"askV":..,
   "bflag":..,"aflag":..,"vol":..}, ...}

Purpose: queue-drain dynamics for order timing — the 2026-12-30 BANPU
read (ask 12.10 x 42k building pre-open) was a single snapshot; a 90s
series shows how the queue builds/drains around the bell.

Long-running oneshot under settrade-depth-monitor.timer (ssot.jobs.yml):
starts ~09:15 ICT, exits after the window. Bridge round-trip is ~60-75s
(queue poll + eval), so effective cadence ~= interval; failures back off
(cap 10min) and never kill the run — a dead bridge shows as a gap in the
jsonl, distinguishable from a quiet tape by the missing timestamps.

Usage:
  settrade-depth-monitor.py [--once] [--interval 90] [--symbols A,B]
      [--start 09:30] [--end 16:50] [--out DIR]
Env: SETDEPTH_SYMBOLS, SETDEPTH_OUT_DIR, SETDEPTH_OFF_FILE
     (~/.config/settrade-depth-monitor.off disables the run).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(os.environ.get("CHABA_REPO", Path.home() / "CascadeProjects/chaba"))
sys.path.insert(0, str(REPO / "scripts"))
from lib import settrade_api  # noqa: E402

ICT = timezone(timedelta(hours=7))
OUT_DIR = Path(os.environ.get("SETDEPTH_OUT_DIR",
                              Path.home() / "set-eval" / "depth"))
OFF_FILE = Path(os.environ.get(
    "SETDEPTH_OFF_FILE", Path.home() / ".config/settrade-depth-monitor.off"))
DEFAULT_SYMBOLS = [
    "BANPU", "AEONTS", "BBL", "RCL", "SIRI", "SPALI", "TOP",
    "PTT", "PTTEP", "PTTGC", "KBANK",
]
FAIL_BACKOFF_S = 60
FAIL_BACKOFF_MAX_S = 600


def say(msg):
    print(f"{datetime.now(ICT):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def parse_hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def in_window(now: datetime, start_m: int, end_m: int) -> bool:
    if now.weekday() >= 5:
        return False
    cur = now.hour * 60 + now.minute + now.second / 60
    return start_m <= cur < end_m


def poll_once(symbols, outdir: Path, timeout: int, tag: str = "") -> dict:
    snap = settrade_api.snapshot_compact(symbols, timeout=timeout)
    line = {"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "tag": tag or None, "snap": snap}
    line = {k: v for k, v in line.items() if v is not None}
    day = datetime.now(ICT).strftime("%Y-%m-%d")
    day_dir = outdir / day
    day_dir.mkdir(parents=True, exist_ok=True)
    path = day_dir / "depth.jsonl"
    with open(path, "a") as f:
        f.write(json.dumps(line, separators=(",", ":")) + "\n")
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true",
                    help="single poll then exit (verification/manual)")
    ap.add_argument("--interval", type=int,
                    default=int(os.environ.get("SETDEPTH_INTERVAL", "90")),
                    help="seconds between polls (default 90)")
    ap.add_argument("--symbols",
                    default=os.environ.get("SETDEPTH_SYMBOLS",
                                           ",".join(DEFAULT_SYMBOLS)))
    ap.add_argument("--start", default="09:30", help="window open ICT HH:MM")
    ap.add_argument("--end", default="16:50", help="window close ICT HH:MM")
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--timeout", type=int, default=300,
                    help="per-eval bridge timeout seconds")
    a = ap.parse_args()

    if OFF_FILE.exists():
        say(f"off switch present: {OFF_FILE} — exiting")
        return 0

    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    start_m, end_m = parse_hhmm(a.start), parse_hhmm(a.end)
    outdir = Path(a.out)

    if a.once:
        try:
            line = poll_once(symbols, outdir, a.timeout)
        except Exception as e:
            say(f"poll failed: {e}")
            return 1
        n = len(line.get("snap") or {})
        say(f"once: {n}/{len(symbols)} symbols -> {outdir}")
        return 0

    say(f"monitor start: {len(symbols)} symbols every {a.interval}s "
        f"window {a.start}-{a.end} ICT -> {outdir}")
    fails = 0
    while True:
        now = datetime.now(ICT)
        if not in_window(now, start_m, end_m):
            # before open: sleep toward window; after close: exit
            cur = now.hour * 60 + now.minute
            if cur >= end_m or now.weekday() >= 5:
                say("window closed — exiting")
                return 0
            wake = now.replace(hour=start_m // 60, minute=start_m % 60,
                               second=0, microsecond=0)
            if wake <= now:
                wake += timedelta(days=1)
            say(f"pre-open: sleeping {int((wake - now).total_seconds())}s")
            time.sleep(min(60, max(1, (wake - now).total_seconds())))
            continue
        t0 = time.time()
        try:
            line = poll_once(symbols, outdir, a.timeout)
            n = len(line.get("snap") or {})
            fails = 0
            say(f"poll ok: {n}/{len(symbols)} symbols "
                f"({time.time() - t0:.0f}s)")
        except Exception as e:
            fails += 1
            say(f"poll failed ({fails}): {e}")
        # cadence: interval measured from poll start; failures back off
        wait = a.interval - (time.time() - t0) if fails == 0 else \
            min(FAIL_BACKOFF_S * fails, FAIL_BACKOFF_MAX_S)
        time.sleep(max(5, wait))


if __name__ == "__main__":
    sys.exit(main())
