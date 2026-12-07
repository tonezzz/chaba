#!/usr/bin/env python3
"""job-runs.py — agent-facing query door over the job-run metadata
plane (card job-run-metadata-rollout-distill).

Reads MDDB collection "job-runs" (written by scripts/ops/job-emit.py
via ExecStopPost on every emit_run job + the ansible-ledger bridge) —
health checks and last-run lookups WITHOUT ssh probes or journalctl.

Subcommands:
    list    [--job ID] [--host H] [--kind KIND] [--since 24h|7d|ISO]
            [--limit N] [--failures] [--json]
        Run envelopes, oldest->newest. --failures keeps rc!=0 /
        non-success runs only.
    last    <job_id> [--host H] [--json]
        Newest envelope for a job — the skip-if-fresh primitive:
        consumers compare ts_end/duration_s/rc against their own
        cadence before deciding to run/probe.
    stats   [--since 7d] [--json]
        Per (job_id, host): runs, failures, last ts_end, median
        duration_s — the distill view.

Env: MDDB_BASE_URL / MDDB_CMS_URL / MDDB_BASE (default
http://100.102.134.91:11027/v1), JOBRUNS_MAX_PAGES (scan ceiling,
default 40 = 40k docs).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import jobruns  # noqa: E402


def _parse_since(s: str):
    """'24h'/'7d'/'90m' or ISO-8601 -> datetime."""
    s = s.strip()
    if len(s) >= 2 and s[-1] in "hmd" and s[:-1].isdigit():
        n = int(s[:-1])
        delta = {"m": timedelta(minutes=n), "h": timedelta(hours=n),
                 "d": timedelta(days=n)}[s[-1]]
        return datetime.now(timezone.utc) - delta
    return jobruns._parse_ts(s) or datetime.now(timezone.utc)


def _fmt_env(e: dict) -> str:
    dur = e.get("duration_s")
    dur_s = f"{dur:>8.1f}s" if isinstance(dur, (int, float)) else "     —  "
    rc = e.get("rc")
    rc_s = "-" if rc is None else str(rc)
    flag = " FAIL" if jobruns.is_failure(e) else ""
    return (f"{str(e.get('ts_end') or '?')[:19]:19}  "
            f"{str(e.get('job_id'))[:38]:38}  {str(e.get('host'))[:10]:10} "
            f"rc={rc_s:>4} {str(e.get('service_result') or '-')[:12]:12} "
            f"{dur_s}{flag}")


def cmd_list(a) -> int:
    runs = jobruns.fetch_runs(
        since=_parse_since(a.since) if a.since else None,
        job_id=a.job, host=a.host, kind=a.kind,
        max_pages=a.max_pages)
    if a.failures:
        runs = [e for e in runs if jobruns.is_failure(e)]
    if a.limit:
        runs = runs[-a.limit:] if a.limit > 0 else runs[:a.limit]
    if a.json:
        print(json.dumps(runs, indent=1, default=str))
        return 0
    if not runs:
        print("no job-run envelopes matched")
        return 0
    print(f"{'ts_end':19}  {'job_id':38}  {'host':10}  "
          f"{'rc':>4} {'result':12} {'dur':>9}")
    for e in runs:
        print(_fmt_env(e))
    print(f"# {len(runs)} run(s)")
    return 0


def cmd_last(a) -> int:
    runs = jobruns.fetch_runs(job_id=a.job_id, host=a.host,
                              max_pages=a.max_pages)
    if not runs:
        print(f"no job-run envelopes for {a.job_id}"
              + (f" on {a.host}" if a.host else ""), file=sys.stderr)
        return 1
    env = runs[-1]
    if a.json:
        print(json.dumps(env, indent=1, default=str))
    else:
        print(_fmt_env(env))
    return 0


def cmd_stats(a) -> int:
    since = _parse_since(a.since) if a.since else None
    runs = jobruns.fetch_runs(since=since, max_pages=a.max_pages)
    groups: dict = {}
    for e in runs:
        groups.setdefault((e.get("job_id"), e.get("host")), []).append(e)
    rows = []
    for (jid, host), es in sorted(groups.items()):
        durs = [e["duration_s"] for e in es
                if isinstance(e.get("duration_s"), (int, float))]
        fails = sum(1 for e in es if jobruns.is_failure(e))
        rows.append({
            "job_id": jid, "host": host, "runs": len(es),
            "failures": fails,
            "last_ts_end": es[-1].get("ts_end"),
            "last_rc": es[-1].get("rc"),
            "median_duration_s": (round(statistics.median(durs), 3)
                                  if durs else None),
        })
    if a.json:
        print(json.dumps(rows, indent=1, default=str))
        return 0
    print(f"{'job_id':38} {'host':10} {'runs':>5} {'fail':>5} "
          f"{'med_dur':>9}  last_ts_end")
    for r in rows:
        med = (f"{r['median_duration_s']:>9.1f}"
               if r["median_duration_s"] is not None else "        —")
        print(f"{str(r['job_id'])[:38]:38} {str(r['host'])[:10]:10} "
              f"{r['runs']:>5} {r['failures']:>5} {med}  "
              f"{r['last_ts_end']}")
    print(f"# {len(rows)} job(s), {len(runs)} run(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["list", "last", "stats"])
    ap.add_argument("job_id", nargs="?", help="last: job id to look up")
    ap.add_argument("--job", dest="job", help="list: exact job_id filter")
    ap.add_argument("--host")
    ap.add_argument("--kind", help="list: envelope kind (job-run|ansible-run)")
    ap.add_argument("--since", default="24h",
                    help="list/stats window: 90m|24h|7d|ISO (default 24h; "
                         "'all' for no window)")
    ap.add_argument("--limit", type=int, default=0,
                    help="list: keep last N rows (negative = first N)")
    ap.add_argument("--failures", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--max-pages", type=int,
                    default=int(__import__("os").environ.get(
                        "JOBRUNS_MAX_PAGES", jobruns.MAX_PAGES)))
    a = ap.parse_args()
    if a.cmd == "last" and not a.job_id:
        ap.error("last requires <job_id>")
    if a.since == "all":
        a.since = None
    if a.cmd == "list":
        return cmd_list(a)
    if a.cmd == "last":
        return cmd_last(a)
    return cmd_stats(a)


if __name__ == "__main__":
    sys.exit(main())
