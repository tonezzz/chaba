#!/usr/bin/env python3
"""trading-loop-verify.py — one-shot verification of the daily trading loop.

Checks every surface the trading-daily-* jobs are supposed to touch for a
given ICT date, producer AND consumer side:

  1. job-runs envelope  — ~/var/chaba/reports/job-runs.jsonl has a
     service_result=success run for each trading-daily-* job on the date
  2. loop_state.json    — ~/set-eval/shadow-alerts/loop_state.json has
     briefs[date], track[date:midday], track[date:close], reconciles[date]
  3. journal.jsonl      — plan records for the date exist
  4. daily-loop.log     — last run's receipts: chabagold/publish/wiki ok

Usage:
    trading-loop-verify.py [YYYY-MM-DD]     # default: today (ICT)
    trading-loop-verify.py --json           # machine-readable output

Exit 0 = all expected surfaces present; 1 = any FAIL; 2 = state files
missing entirely (wrong host / not provisioned).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICT = timezone(timedelta(hours=7))
STATE_DIR = Path.home() / "set-eval" / "shadow-alerts"
LOOP_LOG = Path.home() / "set-eval" / "daily-loop.log"
JOB_RUNS = Path.home() / "var" / "chaba" / "reports" / "job-runs.jsonl"

JOBS = [
    "trading-shadow-alerts",
    "trading-daily-brief",
    "trading-daily-track-midday",
    "trading-daily-track-close",
    "trading-daily-reconcile",
]

# ICT wall-clock the job is expected to have completed by (timer +
# observed runtime + grace). Before this, a missing run is WARN not FAIL.
EXPECTED_BY = {
    "trading-shadow-alerts": (7, 50),
    "trading-daily-brief": (8, 50),
    "trading-daily-track-midday": (12, 55),
    "trading-daily-track-close": (16, 10),
    "trading-daily-reconcile": (17, 40),
}
GRACE_MIN = 30


def today_ict() -> str:
    return datetime.now(ICT).date().isoformat()


def load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def last_log_receipts(path: Path) -> dict | None:
    """Parse the last JSON object block appended to daily-loop.log."""
    try:
        text = path.read_text(errors="replace")
    except Exception:
        return None
    # run blocks start with '{' at column 0 and end with a lone '}'
    start = text.rfind("\n{\n")
    if start < 0:
        start = text.find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:].strip())
    except Exception:
        return None


def job_runs_for(date: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    try:
        for line in JOB_RUNS.read_text(errors="replace").splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("kind") != "job-run" or not str(r.get("ts_start", "")).startswith(date):
                continue
            jid = r.get("job_id")
            if jid in JOBS:
                out[jid] = r  # file is append-ordered; last wins
    except Exception:
        pass
    return out


def journal_kinds(date: str) -> dict[str, int]:
    kinds: dict[str, int] = {}
    p = STATE_DIR / "journal.jsonl"
    try:
        for line in p.read_text(errors="replace").splitlines():
            if date not in line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            k = r.get("kind", "?")
            kinds[k] = kinds.get(k, 0) + 1
    except Exception:
        pass
    return kinds


def verify(date: str) -> tuple[list[dict], bool]:
    results: list[dict] = []

    def add(name, status, detail=""):
        results.append({"check": name, "status": status, "detail": detail})

    if not STATE_DIR.exists():
        add("state-dir", "FAIL", f"{STATE_DIR} missing — wrong host?")
        return results, False

    # 1. job-run envelopes
    runs = job_runs_for(date)
    now = datetime.now(ICT)
    today = now.date().isoformat()
    for jid in JOBS:
        r = runs.get(jid)
        if r is None:
            hh, mm = EXPECTED_BY[jid]
            due = now.replace(hour=hh, minute=mm, second=0, microsecond=0) \
                + timedelta(minutes=GRACE_MIN)
            if date == today and now < due:
                add(f"job:{jid}", "WARN", f"scheduled ~{hh:02d}:{mm:02d} ICT — not yet due")
            elif date == today and now.weekday() >= 5:
                add(f"job:{jid}", "WARN", "weekend — trading jobs do not run")
            else:
                add(f"job:{jid}", "FAIL", "no run on date")
        elif r.get("service_result") == "success" and r.get("rc") == 0:
            add(f"job:{jid}", "PASS", f"rc=0 {r.get('duration_s')}s")
        else:
            add(f"job:{jid}", "FAIL",
                f"rc={r.get('rc')} result={r.get('service_result')}")

    # 2. loop_state surfaces
    st = load_json(STATE_DIR / "loop_state.json") or {}
    b = (st.get("briefs") or {}).get(date)
    if b is None:
        add("state:brief", "FAIL", "no briefs entry")
    elif b.get("errors"):
        add("state:brief", "FAIL", f"errors={b['errors']}")
    else:
        add("state:brief", "PASS",
            f"plans={b.get('plans')} regime_as_of={b.get('regime_as_of')}")

    track = st.get("track") or {}
    for slot in ("midday", "close"):
        t = track.get(f"{date}:{slot}")
        if t is None:
            add(f"state:track-{slot}", "WARN", "not run yet (or not scheduled)")
        else:
            add(f"state:track-{slot}", "PASS",
                f"at={t.get('at')} dev={t.get('deviations')} mat={t.get('material')}")

    rec = (st.get("reconciles") or {}).get(date)
    if rec is None:
        add("state:reconcile", "WARN", "not run yet (fires ~17:30)")
    else:
        m = rec.get("marks") or {}
        add("state:reconcile", "PASS",
            f"closures={rec.get('closures')} marked={m.get('marked')} stale={m.get('stale')}")

    # 3. journal records
    kinds = journal_kinds(date)
    if not kinds:
        add("journal", "FAIL", "no records for date")
    else:
        add("journal", "PASS", " ".join(f"{k}={v}" for k, v in sorted(kinds.items())))

    # 4. publish receipts from daily-loop.log
    receipts = last_log_receipts(LOOP_LOG)
    if receipts is None:
        add("receipts", "WARN", "daily-loop.log unreadable/empty")
    else:
        cg = receipts.get("chabagold") or {}
        pub = receipts.get("publish") or {}
        wiki = receipts.get("wiki") or {}
        ok = cg.get("ok") and pub.get("ok") and wiki.get("ok")
        detail = (f"gold_msg={cg.get('message_id')} pub={pub.get('idempotency_key')} "
                  f"wiki_revid={(wiki.get('readback') or {}).get('revid')}")
        # receipts are the LAST run in the log — for past dates the key's
        # date segment tells us whether they actually belong to `date`
        key = pub.get("idempotency_key") or ""
        key_date = key.split(":")[1] if key.count(":") >= 2 else ""
        if key_date and key_date != date:
            add("receipts", "WARN",
                f"latest log run is for {key_date}, not {date} — {detail}")
        else:
            add("receipts", "PASS" if ok else "FAIL", detail)

    hard_fail = any(r["status"] == "FAIL" for r in results)
    return results, not hard_fail


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    date = args[0] if args else today_ict()
    as_json = "--json" in sys.argv

    if not STATE_DIR.exists() and not JOB_RUNS.exists():
        print(f"trading-loop-verify: no trading state on this host "
              f"(expected {STATE_DIR})", file=sys.stderr)
        return 2

    results, ok = verify(date)
    if as_json:
        print(json.dumps({"date": date, "ok": ok, "checks": results}, indent=1))
    else:
        print(f"trading-loop-verify — {date} (ICT)")
        for r in results:
            print(f"  [{r['status']:4}] {r['check']:<38} {r['detail']}")
        print(f"  => {'OK' if ok else 'FAILURES PRESENT'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
