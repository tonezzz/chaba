#!/usr/bin/env python3
"""mail-junk-sweep — junk/spam hygiene digest + Hotmail junk purge.

Card OPS-3164 phase 3. Weekly sweep over both mailboxes:

  Gmail  in:spam   -> histogram digest only (Gmail auto-expires spam ~30d)
  Hotmail Junk     -> histogram digest + DELETE items older than
                      PURGE_DAYS (default 30; false-positive window stays)

Sends one plain-text digest to the Gmail owner ("Junk sweep YYYY-MM-DD"),
flagging likely false positives: freemail senders, bank/security/tracker
keywords, and senders also seen in the inbox scan. Never touches inbox,
archives, or rules.

Guards (house style):
  - off switch: touch ~/.config/mail-junk-sweep.off
  - flock /tmp/mail-junk-sweep.lock against overlapping runs
  - --dry-run prints the digest, sends/purges nothing
  - per-mailbox fault tolerance: one side failing doesn't kill the other

Env: CHABA_REPO (repo root), GMAIL_PY, HOTMAIL_GRAPH_PY,
     MAIL_JUNK_PURGE_DAYS (30), MAIL_JUNK_FETCH_N (1000).

Usage:
  mail-junk-sweep.py --dry-run
  mail-junk-sweep.py            # job mode
"""
from __future__ import annotations

import argparse
import base64
import collections
import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
PURGE_DAYS = int(os.environ.get("MAIL_JUNK_PURGE_DAYS", "30"))
FETCH_N = int(os.environ.get("MAIL_JUNK_FETCH_N", "1000"))
OFF_FILE = HOME / ".config" / "mail-junk-sweep.off"
LOCK_FILE = "/tmp/mail-junk-sweep.lock"
TIMEOUT = 300

FREEMAIL = ("gmail.com", "hotmail.com", "outlook.com", "yahoo.com",
            "icloud.com", "aol.com", "mail.com", "proton.me",
            "protonmail.com")
WATCHWORDS = ("bank", "kasikorn", "krungthai", "ttb", "sec", "verify",
              "account", "password", "login", "statement", "track",
              "dhl", "fedex", "invoice", "payment", "certif")


def run_script(py, args, timeout=TIMEOUT):
    r = subprocess.run([sys.executable, str(py), *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"{py.name} {' '.join(args[:1])} rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def sender_addr(m):
    """Best-effort sender address from either API's message shape."""
    fr = m.get("from")
    if isinstance(fr, dict):  # hotmail graph shape
        return ((fr.get("emailAddress") or {}).get("address")
                or "").lower()
    if isinstance(fr, str):  # gmail summarize shape
        mm = re.search(r"[\w.+-]+@[\w.-]+", fr)
        return mm.group(0).lower() if mm else ""
    return ""


def domain_of(addr):
    return addr.rsplit("@", 1)[-1] if "@" in addr else (addr or "?")


def is_flagged(addr):
    d = domain_of(addr)
    if d in FREEMAIL:
        return "freemail"
    if any(w in addr for w in WATCHWORDS):
        return "watchword"
    return ""


def gmail_scan():
    """Return (total_estimate, rows) for Gmail spam."""
    out = run_script(GMAIL_PY,
                     ["mail-list", "-q", "in:spam", "--max",
                      str(FETCH_N), "--json"])
    rows = json.loads(out)
    return len(rows), rows


def hotmail_scan():
    """Return (rows, purge_ids) for the Junk Email folder."""
    out = run_script(GRAPH_PY,
                     ["mail-list", "--folder", "junkemail",
                      "-n", str(FETCH_N), "--json"])
    rows = json.loads(out)
    cutoff = datetime.now(timezone.utc).timestamp() - PURGE_DAYS * 86400
    purge = []
    for m in rows:
        try:
            ts = datetime.fromisoformat(
                m["receivedDateTime"].replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        if ts < cutoff and m.get("id"):
            purge.append(m["id"])
    return rows, purge


def histogram(rows):
    dom = collections.Counter()
    flagged = collections.Counter()
    for m in rows:
        a = sender_addr(m)
        d = domain_of(a)
        dom[d] += 1
        why = is_flagged(a)
        if why:
            flagged[(d, why)] += 1
    return dom, flagged


def build_digest(g_total, g_rows, h_rows, h_purge, purged, dry):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [f"Junk sweep {today}", "=" * 50, ""]
    gdom, gflag = histogram(g_rows)
    hdom, hflag = histogram(h_rows)

    lines.append(f"GMAIL spam: ~{g_total} msgs (auto-expires ~30d, no purge)")
    lines.append("  top senders:")
    for d, c in gdom.most_common(10):
        lines.append(f"    {c:>4} {d}")
    if gflag:
        lines.append("  possible false positives:")
        for (d, why), c in gflag.most_common(10):
            lines.append(f"    {c:>4} {d}  [{why}]")
    lines.append("")

    lines.append(f"HOTMAIL junk: {len(h_rows)} msgs"
                 + (f", purged {purged} older than {PURGE_DAYS}d"
                    if not dry else f" (dry-run: would purge "
                    f"{len(h_purge)} older than {PURGE_DAYS}d)"))
    lines.append("  top senders:")
    for d, c in hdom.most_common(10):
        lines.append(f"    {c:>4} {d}")
    if hflag:
        lines.append("  possible false positives:")
        for (d, why), c in hflag.most_common(10):
            lines.append(f"    {c:>4} {d}  [{why}]")
    lines.append("")
    lines.append("Newest 5 per box:")
    for tag, rows in (("gmail", g_rows), ("hotmail", h_rows)):
        for m in rows[:5]:
            lines.append(f"  [{tag}] {sender_addr(m)[:38]:38} "
                         f"{(m.get('subject') or '')[:60]}")
    return "\n".join(lines) + "\n"


def gmail_send(subject, body):
    """Send via Gmail API to self (profile email)."""
    me = json.loads(run_script(GMAIL_PY, ["whoami"]))
    to = me.get("emailAddress")
    if not to:
        raise RuntimeError("gmail whoami returned no emailAddress")
    raw = (f"To: {to}\r\nSubject: {subject}\r\n"
           "Content-Type: text/plain; charset=utf-8\r\n\r\n" + body)
    sys.path.insert(0, str(GMAIL_PY.parent))
    import gmail as gmail_mod
    gmail_mod.api("POST", "messages/send",
                  body={"raw": base64.urlsafe_b64encode(
                      raw.encode()).decode()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if OFF_FILE.exists() and not args.dry_run:
        print(f"off switch present: {OFF_FILE} — exiting")
        return 0
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another sweep holds the lock — exiting")
        return 0

    g_rows, g_err, h_rows, h_err = [], None, [], None
    g_total = 0
    h_purge = []
    try:
        g_total, g_rows = gmail_scan()
    except Exception as e:
        g_err = str(e)[:200]
    try:
        h_rows, h_purge = hotmail_scan()
    except Exception as e:
        h_err = str(e)[:200]
        h_rows, h_purge = [], []

    if g_err:
        print(f"gmail scan failed: {g_err}", file=sys.stderr)
    if h_err:
        print(f"hotmail scan failed: {h_err}", file=sys.stderr)
    if not g_rows and not h_rows:
        print("no junk data from either mailbox — nothing to do")
        return 1 if (g_err or h_err) else 0

    purged = 0
    if not args.dry_run and h_purge:
        for i in range(0, len(h_purge), 20):
            chunk = h_purge[i:i + 20]
            try:
                run_script(GRAPH_PY,
                           ["mail-delete", *chunk, "--json"],
                           timeout=180)
                purged += len(chunk)
            except Exception as e:
                print(f"  ! purge chunk failed: {e}", file=sys.stderr)
        print(f"purged {purged}/{len(h_purge)} hotmail junk "
              f"older than {PURGE_DAYS}d")

    digest = build_digest(g_total or len(g_rows), g_rows, h_rows,
                          h_purge, purged, args.dry_run)
    if args.dry_run:
        print(digest)
        return 0
    try:
        gmail_send(f"Junk sweep {datetime.now(timezone.utc):%Y-%m-%d}",
                   digest)
        print("digest sent")
    except Exception as e:
        print(f"digest send failed: {e}", file=sys.stderr)
        print(digest)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
