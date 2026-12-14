#!/usr/bin/env python3
"""Read-only audit: which Devin models are local sessions using per host?

Free right now (2026-11-27): swe-2 / swe-2-flash families and swe-2.1
(promos end Nov 30 / Dec 4 18:00 UTC / Dec 8). Anything else — GPT,
adaptive, Claude, *-lightning — is paid and can draw on-demand balance.
"""
import collections
import subprocess
import sys

HOSTS = ["idc02", "tony-omen", "tony-dell", "con01"]
PAID_HINT = ("gpt-", "adaptive", "claude", "lightning")

CODE = '''python3 - <<"PY"
import sqlite3, collections, os, time
p = os.path.expanduser("~/.local/share/devin/cli/sessions.db")
if not os.path.exists(p):
    print("no sessions.db")
    raise SystemExit
con = sqlite3.connect("file:" + p + "?mode=ro", uri=True)
con.row_factory = sqlite3.Row
since = int(time.time()) - 30 * 86400
rows = con.execute("select model from sessions where created_at>=?", (since,)).fetchall()
c = collections.Counter((x["model"] or "unknown") for x in rows)
paid = {k: v for k, v in c.items() if any(h in k.lower() for h in ("gpt-", "adaptive", "claude", "lightning"))}
print("total=%d paid=%s" % (len(rows), paid or "none"))
PY'''


def main() -> int:
    bad = False
    for host in HOSTS:
        try:
            r = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, CODE],
                capture_output=True, text=True, timeout=40)
            line = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr).strip() else "no output"
            print(f"{host:12} {line}")
            if "paid=none" not in line and "no sessions.db" not in line:
                bad = True
        except Exception as exc:
            print(f"{host:12} ERROR {type(exc).__name__}")
            bad = True
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
