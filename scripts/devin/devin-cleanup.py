#!/usr/bin/env python3
"""Delete Devin sessions older than N days; vacuum best-effort.

Deletes are ordinary WAL transactions — safe while Devin runs (the desktop
lock no longer gates them; it only ever protected the VACUUM). The VACUUM
is attempted once at the end and skipped cleanly when the db is busy:
compaction is owned by the patient devin-vacuum-idle jobs
(session-prune.py --vacuum-only), which wait for a real idle window.
"""
import datetime
import os
import sqlite3
import sys
import time

DB = os.path.expanduser("~/.local/share/devin/cli/sessions.db")
LOG = os.path.expanduser("~/.local/share/devin/cli/cleanup.log")
DAYS = 7

# Child tables keyed by session_id — same set session-prune.py deletes.
# The old version only removed message_nodes/tool_call_state/sessions,
# orphaning prompt_history/rendered_commits/subagent_heads rows.
CHILD_TABLES = (
    "prompt_history", "message_nodes", "tool_call_state",
    "rendered_commits", "subagent_heads",
)
DELETE_CHUNK = 25


def log(msg: str):
    ts = datetime.datetime.now().isoformat()
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def main():
    if not os.path.exists(DB):
        log(f"Abort: database not found at {DB}")
        return 0

    cutoff = int(time.time()) - DAYS * 86400
    log(f"Cleanup sessions older than {DAYS} days (cutoff {cutoff})")

    conn = sqlite3.connect(DB, timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        latest = conn.execute(
            "SELECT id FROM sessions ORDER BY last_activity_at DESC LIMIT 1"
        ).fetchone()
        latest_id = latest[0] if latest else None

        rows = conn.execute(
            "SELECT id, title, last_activity_at FROM sessions "
            "WHERE last_activity_at < ? AND id != ?",
            (cutoff, latest_id),
        ).fetchall()

        if not rows:
            log("No sessions to delete")
        else:
            ids = [r[0] for r in rows]
            log(f"Deleting {len(ids)} sessions (chunks of {DELETE_CHUNK})")
            for i in range(0, len(ids), DELETE_CHUNK):
                part = ids[i:i + DELETE_CHUNK]
                ph = ",".join("?" * len(part))
                with conn:
                    for table in CHILD_TABLES:
                        conn.execute(
                            f"DELETE FROM {table} WHERE session_id IN ({ph})",
                            part,
                        )
                    conn.execute(
                        f"DELETE FROM sessions WHERE id IN ({ph})", part)
                log(f"  progress {min(i + DELETE_CHUNK, len(ids))}/{len(ids)}")

        try:
            conn.execute("VACUUM")
            log("VACUUM complete")
        except sqlite3.OperationalError as e:
            log(f"VACUUM skipped: {e} (db busy — devin-vacuum-idle handles it)")

        conn.close()
        log("Cleanup complete")
    except Exception as e:
        log(f"ERROR: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
