#!/usr/bin/env python3
"""hotmail-mail-clean — bulk-delete automated/report mail from the inbox.

One-off cleanup tool (card hotmail-mailbox-consumer follow-up): fetches
unread inbox messages via hotmail-graph.py --json, keeps only messages
whose sender is on the AUTOMATED_SENDERS allowlist, and deletes them via
mail-delete (Graph DELETE -> Deleted Items folder, recoverable ~14 days
in Outlook — NOT a permanent purge).

Explicit allowlist — anything not listed survives, including banks,
security notices, invoices/receipts, personal mail. Extend the set
deliberately; never wildcard it.

Usage:
  hotmail-mail-clean.py            # dry-run: prints what WOULD be deleted
  hotmail-mail-clean.py --apply    # actually delete

Env: CHABA_REPO, HOTMAIL_GRAPH_PY (same as hotmail-mail-watch.py).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
FETCH_N = int(os.environ.get("HOTMAIL_MAIL_CLEAN_FETCH_N", "1000"))
DELETE_CHUNK = 25          # ids per mail-delete invocation
SUBPROCESS_TIMEOUT = 300

# Automated/report senders cleared for deletion 2026-12-05 (Tony-approved
# "everything automated" scope). Deliberately explicit — no wildcards.
AUTOMATED_SENDERS = {
    # GitHub notification flood (CI reports, PR/issue traffic)
    "notifications@github.com",
    "noreply@github.com",
    # hosting provider notices
    "admin@readyidc.com",
    "info@readyidc.com",
    # marketing / newsletters / product updates
    "updates@ultralytics.com",
    "update@grafana.com",
    "robert@melapress.com",
    "discover@withlocals.com",
    "aws-marketing-email-replies@amazon.com",
    "no-reply@thnic.co.th",
    "tikinews@star-board.com",
    "linda@star-board.com",
}

# Explicitly protected — documented so a future edit can't sweep them in:
#   banks/e-bills: krungthai.com, kasikornbank.com, ttbwealth.co.th,
#     ylgcorporation.co.th, mea.or.th
#   security: accountprotection.microsoft.com, accounts.google.com,
#     website@huggingface.co (login alerts)
#   money docs: invoicing@aws.com, secureserver.net, mwa.co.th
#   monitoring: noreply@mxtoolbox.com (blacklist alerts)
#   self: tonezzz@hotmail.com


def run_graph(args, timeout=SUBPROCESS_TIMEOUT):
    r = subprocess.run([sys.executable, str(GRAPH_PY), *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"hotmail-graph {' '.join(args[:1])} rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def sender_of(m):
    return (((m.get("from") or {}).get("emailAddress") or {})
            .get("address") or "?").lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="actually delete (default is dry-run)")
    args = ap.parse_args()

    if not GRAPH_PY.is_file():
        sys.exit(f"hotmail-graph.py not found at {GRAPH_PY}")

    msgs = json.loads(run_graph(
        ["mail-list", "--unread", "-n", str(FETCH_N), "--json"]))
    targets = [m for m in msgs if sender_of(m) in AUTOMATED_SENDERS]
    spared = len(msgs) - len(targets)

    print(f"unread fetched: {len(msgs)} | delete targets: {len(targets)} "
          f"| spared: {spared}")
    by_sender = {}
    for m in targets:
        by_sender[sender_of(m)] = by_sender.get(sender_of(m), 0) + 1
    for s, c in sorted(by_sender.items(), key=lambda x: -x[1]):
        print(f"  {c:4} {s}")

    if not args.apply:
        print("\nDRY-RUN — rerun with --apply to delete "
              "(moves to Deleted Items, recoverable ~14 days).")
        return 0

    ids = [m["id"] for m in targets if m.get("id")]
    done = failed = 0
    for i in range(0, len(ids), DELETE_CHUNK):
        chunk = ids[i:i + DELETE_CHUNK]
        try:
            run_graph(["mail-delete", *chunk], timeout=120)
            done += len(chunk)
        except Exception as e:
            failed += len(chunk)
            print(f"  ! chunk {i // DELETE_CHUNK} failed: {e}",
                  file=sys.stderr)
        if (i // DELETE_CHUNK) % 4 == 0:
            print(f"  progress: {done + failed}/{len(ids)}")
    print(f"deleted: {done} | failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
