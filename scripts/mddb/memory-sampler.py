#!/usr/bin/env python3
"""Sample MDDB service memory into a time series (restart-cadence evidence).

Appends one JSON line per running service per run:
  {"ts": "...", "service": "mddb-ops", "current_mb": 1559.0,
   "peak_mb": 1560.0, "high_mb": 1536.0, "max_mb": 2048.0}

Feeds card restart-cadence-evidence-2026-12 (OPS-3039): from the series
we fit the slope r and headroom H, giving max safe age = H / r_p95 and
T* = argmin_T (c_r/T + E[incident cost | T]) instead of a guessed cadence.

The cgroup files are user-owned, so no root is needed. Lines older than
--keep-days are pruned at most once a day (marker file). Runs as
mddb-memory-sampler.timer (every 5min) on idc03.
"""
import argparse
import fcntl
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

SERVICES = ("mddb", "mddb-cms", "mddb-ops", "mddb-panel")
CGROUP = ("/sys/fs/cgroup/user.slice/user-{uid}.slice/"
          "user@{uid}.service/app.slice/{svc}.service")
DEFAULT_OUT = os.path.expanduser("~/var/chaba/reports/mddb-memory-series.jsonl")


def read_mb(path):
    """cgroup bytes file -> MiB float, or None when absent/'max'."""
    try:
        raw = open(path).read().strip()
    except OSError:
        return None
    if raw == "max":
        return None
    try:
        return round(int(raw) / 1048576, 1)
    except ValueError:
        return None


def prune(path, keep_days):
    """Drop lines older than keep_days. At most once per day (marker)."""
    marker = path + ".pruned"
    try:
        if time.time() - os.stat(marker).st_mtime < 86400:
            return
    except OSError:
        pass
    cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
    tmp = path + ".tmp"
    kept = 0
    try:
        with open(path) as src, open(tmp, "w") as dst:
            for line in src:
                try:
                    ts = json.loads(line).get("ts", "")
                    when = datetime.fromisoformat(ts)
                except (ValueError, TypeError):
                    when = None
                if when is None or when >= cutoff:
                    dst.write(line)
                    kept += 1
        os.replace(tmp, path)
        open(marker, "w").close()
    except OSError as exc:
        print(f"prune skipped: {exc}", file=sys.stderr)
        try:
            os.unlink(tmp)
        except OSError:
            pass
    print(f"pruned to {kept} lines (keep {keep_days}d)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--keep-days", type=int, default=30)
    args = ap.parse_args()

    uid = os.getuid()
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for svc in SERVICES:
        base = CGROUP.format(uid=uid, svc=svc)
        current = read_mb(f"{base}/memory.current")
        if current is None:
            continue  # service not running; its cgroup is gone
        rows.append({
            "ts": ts,
            "service": svc,
            "current_mb": current,
            "peak_mb": read_mb(f"{base}/memory.peak"),
            "high_mb": read_mb(f"{base}/memory.high"),
            "max_mb": read_mb(f"{base}/memory.max"),
        })
    if not rows:
        print("no mddb cgroups found", file=sys.stderr)
        return 1

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
            fh.flush()
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)

    prune(args.out, args.keep_days)
    return 0


if __name__ == "__main__":
    sys.exit(main())
