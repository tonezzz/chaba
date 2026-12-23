#!/usr/bin/env python3
"""hotmail-mail-clean — triage automated/report mail in the unread inbox.

Two-way cleanup (card hotmail-mailbox-consumer follow-up, Tony-approved
2026-12-05):

  DELETE    pure-noise automated senders (GitHub notifications,
            newsletters/marketing) -> mail-delete (Deleted Items,
            recoverable ~14 days in Outlook)
  REVIEW    automated senders that may carry real information
            (hosting notices) OR any automated mail with attachments
            -> moved to the "Auto-Review" folder for human review
            BEFORE any delete decision
  KEEP      everything else — banks, security, invoices/receipts,
            monitoring, personal mail — untouched

Explicit sender lists — no wildcards; anything unlisted is KEPT.

Usage:
  hotmail-mail-clean.py            # dry-run triage report
  hotmail-mail-clean.py --apply    # delete + move for real

Env: CHABA_REPO, HOTMAIL_GRAPH_PY, HOTMAIL_MAIL_CLEAN_FETCH_N,
     HOTMAIL_MAIL_CLEAN_REVIEW_FOLDER (default "Auto-Review").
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
REVIEW_FOLDER = os.environ.get("HOTMAIL_MAIL_CLEAN_REVIEW_FOLDER",
                               "Auto-Review")
DELETE_CHUNK = 25
MOVE_CHUNK = 25
SUBPROCESS_TIMEOUT = 300

# Pure-noise automated senders — deleted on --apply.
DELETE_SENDERS = {
    "notifications@github.com",
    "noreply@github.com",
    "updates@ultralytics.com",
    "update@grafana.com",
    "robert@melapress.com",
    "discover@withlocals.com",
    "aws-marketing-email-replies@amazon.com",
    "no-reply@thnic.co.th",
    "tikinews@star-board.com",
    "linda@star-board.com",
}

# Automated senders that may carry real information — moved to
# Auto-Review instead of deleted. Attachments from ANY sender also
# route here when the sender is automated-looking... (see classify:
# hasAttachments only upgrades DELETE->REVIEW, never touches KEEP).
REVIEW_SENDERS = {
    "admin@readyidc.com",
    "info@readyidc.com",
}

# Automated-looking sender domains whose mail is NEVER touched even if
# it has attachments (financial/security/monitoring stay in inbox).
PROTECTED_SUBSTR = (
    "krungthai", "kasikornbank", "ttbwealth", "ylggoldwallet",
    "mea.or.th", "accountprotection.microsoft.com",
    "accounts.google.com", "huggingface.co", "invoicing@aws.com",
    "secureserver.net", "mwa.co.th", "mxtoolbox.com",
)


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


def is_protected(sender):
    return any(p in sender for p in PROTECTED_SUBSTR)


def classify(m):
    """-> 'delete' | 'review' | 'keep'."""
    sender = sender_of(m)
    if is_protected(sender):
        return "keep"
    if sender in DELETE_SENDERS:
        # attachments upgrade noise -> review (might carry real data)
        return "review" if m.get("hasAttachments") else "delete"
    if sender in REVIEW_SENDERS:
        return "review"
    return "keep"


def chunks(ids, n):
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="actually delete/move (default is dry-run)")
    args = ap.parse_args()

    if not GRAPH_PY.is_file():
        sys.exit(f"hotmail-graph.py not found at {GRAPH_PY}")

    msgs = json.loads(run_graph(
        ["mail-list", "--unread", "-n", str(FETCH_N), "--json"]))
    buckets = {"delete": [], "review": [], "keep": []}
    for m in msgs:
        buckets[classify(m)].append(m)

    print(f"unread fetched: {len(msgs)}")
    print(f"  delete : {len(buckets['delete'])}")
    print(f"  review : {len(buckets['review'])}  -> folder '{REVIEW_FOLDER}'")
    print(f"  keep   : {len(buckets['keep'])}")
    for label in ("delete", "review"):
        by_sender = {}
        for m in buckets[label]:
            s = sender_of(m)
            by_sender[s] = by_sender.get(s, 0) + 1
        for s, c in sorted(by_sender.items(), key=lambda x: -x[1])[:12]:
            print(f"    {label:6} {c:4} {s}")

    if not args.apply:
        print("\nDRY-RUN — rerun with --apply to execute "
              "(delete -> Deleted Items ~14d; review -> moved, reversible).")
        return 0

    # ensure review folder exists (create is idempotent-ish: 409 -> reuse)
    try:
        run_graph(["mail-folder-create", REVIEW_FOLDER])
    except RuntimeError as e:
        if "ErrorFolderExists" not in str(e) and "already exists" not in str(e).lower():
            print(f"  ! folder create failed: {e}", file=sys.stderr)

    d_ids = [m["id"] for m in buckets["delete"] if m.get("id")]
    done = failed = 0
    for chunk in chunks(d_ids, DELETE_CHUNK):
        try:
            run_graph(["mail-delete", *chunk], timeout=120)
            done += len(chunk)
        except Exception as e:
            failed += len(chunk)
            print(f"  ! delete chunk failed: {e}", file=sys.stderr)
        if (done + failed) % 100 < DELETE_CHUNK:
            print(f"  delete progress: {done + failed}/{len(d_ids)}")
    print(f"deleted: {done} | failed: {failed}")

    r_ids = [m["id"] for m in buckets["review"] if m.get("id")]
    moved = mfailed = 0
    for chunk in chunks(r_ids, MOVE_CHUNK):
        for mid in chunk:
            try:
                run_graph(["mail-move", mid, "--folder", REVIEW_FOLDER],
                          timeout=60)
                moved += 1
            except Exception as e:
                mfailed += 1
                print(f"  ! move failed {mid[:30]}: {e}", file=sys.stderr)
        if (moved + mfailed) % 50 < MOVE_CHUNK:
            print(f"  move progress: {moved + mfailed}/{len(r_ids)}")
    print(f"moved to {REVIEW_FOLDER}: {moved} | failed: {mfailed}")
    return 1 if (failed or mfailed) else 0


if __name__ == "__main__":
    sys.exit(main())
