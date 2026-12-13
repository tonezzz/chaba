#!/usr/bin/env python3
"""Vacuum Devin sessions.db and delete sessions older than N days."""
import datetime
import os
import sqlite3
import sys
import time

LOCK = os.path.expanduser("~/.config/Devin/code.lock")
DB = os.path.expanduser("~/.local/share/devin/cli/sessions.db")
LOG = os.path.expanduser("~/.local/share/devin/cli/cleanup.log")
DAYS = 7


def log(msg: str):
    ts = datetime.datetime.now().isoformat()
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def main():
    if os.path.exists(LOCK):
        log(f"Abort: {LOCK} exists (Devin appears to be running)")
        return 0

    if not os.path.exists(DB):
        log(f"Abort: database not found at {DB}")
        return 0

    cutoff = int(time.time()) - DAYS * 86400
    log(f"Cleanup sessions older than {DAYS} days (cutoff {cutoff})")

    conn = sqlite3.connect(DB)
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
            log(f"Deleting {len(rows)} sessions")
            ids = tuple(r[0] for r in rows)
            placeholders = ",".join("?" * len(ids))
            conn.execute(
                f"DELETE FROM message_nodes WHERE session_id IN ({placeholders})",
                ids,
            )
            conn.execute(
                f"DELETE FROM tool_call_state WHERE session_id IN ({placeholders})",
                ids,
            )
            conn.execute(
                f"DELETE FROM sessions WHERE id IN ({placeholders})", ids
            )
            conn.commit()

        log("Running VACUUM")
        conn.execute("VACUUM")
        conn.close()
        log("Cleanup complete")
    except Exception as e:
        log(f"ERROR: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
