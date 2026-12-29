#!/usr/bin/env python3
"""db-freshness-watchdog — reader-green/writer-dead guard for chaba DB tables.

Card mcp-health-snapshot-reads-stale-data-wir-54d4f9 (2026-12-18): the
mcp-health snapshot read health_checks for ~a month while nothing wrote
it — the timer stayed green, the inbox filled with identical stale
alerts. This watchdog asserts max(<ts_col>) on each declared table is
younger than its bound. It is deliberately generic: adding a freshness
assertion for any future table = appending one dict to CHECKS.

As of PR #373 (2026-12-18) the snapshot calls check_health — a full
~132-service sweep — on every 15-min tick, so health_checks rows are
written continuously; the bound below is ~3 missed ticks.

Runs on tony-dell; queries the chaba-postgres-16 podman container —
locally by default, or on DBFW_PG_SSH (health_checks lives on idc03
after the 2026-10 migration; db chaba). Two alert paths on violation:

  1. exit 1 -> failed oneshot -> tony-dell job-health-sweep (hourly :23)
     -> job-auto-health-tony-dell board card. Survives board-api loss —
     same dead-man pattern as backup-heartbeat-watchdog.
  2. best-effort POST /inbox naming the stale table, 6h repeat
     suppression (state ~/.local/state/db-freshness-watchdog.json) — a
     fast, named signal while the sweep path is the durable backstop.

Env:
  DBFW_PG_CONTAINER  podman container with psql (default chaba-postgres-16)
  DBFW_PG_SSH        when set, run the podman exec over ssh on this host
                     (health_checks lives on idc03's container)
  DBFW_DB / DBFW_DB_USER  database/user (defaults chaba/chaba)
  DBFW_MAX_AGE_MIN   override every check's max_age_min (testing/ops)
  DBFW_NO_ALERT=1    skip the /inbox post (unit still fails)
  BOARD_API          board-api base (default idc03 tailnet endpoint)
  DBFW_STATE         alert-suppression state file path
"""

import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

# Declared freshness assertions. max_age_min should be ~2-3x the writer's
# cadence so one missed tick does not page, but a dead writer is caught
# within the hour.
CHECKS = [
    {
        "name": "health_checks",
        "table": "health_checks",
        "ts_col": "timestamp",
        "max_age_min": 45,
        "note": (
            "writer = check_health via mcp-health-snapshot.timer "
            "(tony-omen, 15min ticks; full ~132-service sweep each tick)"
        ),
    },
]

IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
ALERT_REPEAT_S = 6 * 3600


def env(name, default):
    return os.environ.get(name, default)


def pg_query(sql):
    """Run a read-only query inside the postgres container; return stdout.

    DBFW_PG_SSH=<host> runs the podman exec over ssh — needed when the
    watched tables live on a remote host's container (health_checks moved
    to idc03's chaba-postgres-16; the tony-dell-local table froze
    2026-12-19 and this watchdog false-FAILed for days)."""
    container = env("DBFW_PG_CONTAINER", "chaba-postgres-16")
    db = env("DBFW_DB", "chaba")
    user = env("DBFW_DB_USER", "chaba")
    inner = [
        "podman", "exec", container,
        "psql", "-U", user, "-d", db, "-tA", "-c", sql,
    ]
    ssh_host = env("DBFW_PG_SSH", "")
    if ssh_host:
        # ssh rejoins argv with spaces — quote each arg so the SQL's
        # double-quoted identifiers survive the remote shell parse.
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
               ssh_host, shlex.join(inner)]
    else:
        cmd = inner
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise RuntimeError(
            f"psql rc={p.returncode}: {p.stderr.strip()[:300]}"
        )
    return p.stdout.strip()


def check_age_s(check):
    """Seconds since the newest row, or None when the table is empty."""
    table = check["table"]
    ts_col = check["ts_col"]
    if not IDENT_RE.match(table) or not IDENT_RE.match(ts_col):
        raise ValueError(f"bad identifier {table}.{ts_col}")
    sql = (
        f'SELECT COALESCE(EXTRACT(EPOCH FROM (now() - max("{ts_col}"))), -1)'
        f' FROM "{table}";'
    )
    out = pg_query(sql)
    try:
        age = float(out.splitlines()[0])
    except (ValueError, IndexError):
        raise RuntimeError(f"unparseable query result: {out!r}")
    return None if age < 0 else age


def state_path():
    return Path(env(
        "DBFW_STATE",
        str(Path.home() / ".local" / "state" / "db-freshness-watchdog.json"),
    ))


def last_alert_at():
    try:
        return json.loads(state_path().read_text()).get("at", 0)
    except Exception:
        return 0


def mark_alerted():
    try:
        p = state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"at": int(time.time())}))
    except Exception as e:
        print(f"db-freshness-watchdog: state write failed: {e}",
              file=sys.stderr)


def post_inbox(stale):
    """Best-effort named alert; 6h suppression like mcp-health-snapshot."""
    if env("DBFW_NO_ALERT", "") == "1":
        return
    if time.time() - last_alert_at() < ALERT_REPEAT_S:
        print("alert muted: db-freshness-watchdog inbox alert suppressed (<6h)")
        return
    api = env("BOARD_API", "https://idc03.taila0626a.ts.net:10000")
    lines = "\n".join(
        f"- {c['name']} ({c['table']}.{c['ts_col']}): newest row "
        f"{c['age_min']:.0f}min old > {c['max_age_min']}min bound — "
        f"{c.get('detail', '')}"
        for c in stale
    )
    body = {
        "text": (
            "db-freshness-watchdog: stale table(s) — a reader is reporting "
            f"data nobody is writing\n{lines}"
        ),
        "label": f"db-freshness: {len(stale)} stale table(s)",
        "priority": "high",
        "tags": ["health", "monitoring", "freshness", "db-freshness-watchdog"],
        "owner": "tony",
        "session": "db-freshness-watchdog",
        "subtasks": [
            {"label": f"Investigate {c['name']}", "status": "not_started"}
            for c in stale
        ],
    }
    try:
        req = urllib.request.Request(
            api.rstrip("/") + "/inbox",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as res:
            if res.status == 200:
                mark_alerted()
                print(f"alert filed: db-freshness-watchdog inbox alert posted "
                      f"({len(stale)} stale table(s))")
            else:
                print(f"db-freshness-watchdog: inbox post HTTP {res.status}",
                      file=sys.stderr)
    except Exception as e:
        print(f"db-freshness-watchdog: inbox post failed: {e}",
              file=sys.stderr)


def main():
    override = env("DBFW_MAX_AGE_MIN", "")
    failures = []
    checked = []
    for check in CHECKS:
        max_age = float(override) if override else float(check["max_age_min"])
        name = check["name"]
        try:
            age_s = check_age_s(check)
        except Exception as e:
            failures.append({
                "name": name, "table": check["table"],
                "ts_col": check["ts_col"],
                "max_age_min": max_age, "detail": f"unreadable: {e}",
            })
            continue
        if age_s is None:
            failures.append({
                "name": name, "table": check["table"],
                "ts_col": check["ts_col"],
                "max_age_min": max_age, "detail": "table has no rows",
            })
            continue
        age_min = age_s / 60.0
        checked.append((name, age_min, max_age))
        if age_min > max_age:
            failures.append({
                "name": name, "table": check["table"],
                "ts_col": check["ts_col"], "max_age_min": max_age,
                "age_min": age_min, "detail": check.get("note", ""),
            })

    for name, age_min, max_age in checked:
        print(f"db-freshness-watchdog: {name} newest row {age_min:.1f}min "
              f"old (bound {max_age:g}min)")

    if failures:
        for f in failures:
            age = f.get("age_min")
            age_txt = f"{age:.1f}min old" if age is not None else ""
            print(f"db-freshness-watchdog: FAIL {f['name']} — "
                  f"{age_txt} {f.get('detail', 'stale')}".replace("  ", " "),
                  file=sys.stderr)
        post_inbox(failures)
        return 1

    print(f"db-freshness-watchdog: ok — {len(checked)} table(s) fresh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
