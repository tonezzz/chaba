#!/usr/bin/env python3
"""hotmail-mail-archive — auto-file read inbox mail into Archive/<Topic>/.

Card OPS-1873 (hotmail-auto-archive). Replaces the manual
Inbox Archive/YYYY/topic filing that died ~2020: a scheduled sweep moves
READ inbox messages older than ARCHIVE_AFTER_DAYS into a topic-major
folder skeleton under the well-known Archive folder:

    Archive/Finance/<Sub>/   Archive/Work/<Sub>/   (flat, no year —
    years were collapsed 2026-12-07; search covers date filtering)
    Archive/Notifications/  Archive/General/

Rules (first match wins, substring match on sender address):

  krungthai|ktb.co.th|kasikornbank            -> Finance/Bank-Statements
  ttbwealth|ylggoldwallet|ylgcorporation       -> Finance/Investments
  researchttbw|research@thanachartsec|ka.enews@kasikornasset
                                             -> Finance/Investments
  mea.or.th|amazonaws|aws.amazon|invoicing@aws|secureserver.net|mwa.co.th|godaddy
                                             -> Finance/Receipts-Invoices
  readyidc.com                                 -> Business/Infrastructure
  github.com                                   -> Notifications
  (unmatched)                                  -> General

Guards:
  - read messages older than AFTER_DAYS move directly
  - UNREAD messages older than STALE_UNREAD_DAYS (default 30, 0 disables)
    are marked read first, then moved the same way — stale unread is
    filed, never deleted; recent unread always stays in inbox
  - per-run move cap HOTMAIL_ARCHIVE_MAX_MOVES (default 800) — backlog
    converges over successive runs
  - off switch: touch ~/.config/hotmail-mail-archive.off
  - flock /tmp/hotmail-mail-archive.lock against overlapping runs

Usage:
  hotmail-mail-archive.py --dry-run     # classify + report, move nothing
  hotmail-mail-archive.py               # apply (job mode)
  hotmail-mail-archive.py --init        # create folder skeleton only

Env: CHABA_REPO, HOTMAIL_GRAPH_PY, HOTMAIL_ARCHIVE_AFTER_DAYS (30),
     HOTMAIL_ARCHIVE_MAX_MOVES (800), HOTMAIL_ARCHIVE_FETCH_N (3000).
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
AFTER_DAYS = int(os.environ.get("HOTMAIL_ARCHIVE_AFTER_DAYS", "30"))
STALE_UNREAD_DAYS = int(os.environ.get(
    "HOTMAIL_ARCHIVE_STALE_UNREAD_DAYS", "30"))
MAX_MOVES = int(os.environ.get("HOTMAIL_ARCHIVE_MAX_MOVES", "800"))
FETCH_N = int(os.environ.get("HOTMAIL_ARCHIVE_FETCH_N", "3000"))
NOISE_DAYS = int(os.environ.get("HOTMAIL_ARCHIVE_NOISE_DAYS", "7"))
OFF_FILE = HOME / ".config" / "hotmail-mail-archive.off"
LOCK_FILE = "/tmp/hotmail-mail-archive.lock"
SKIP_FILE = HOME / ".config" / "hotmail-mail-archive.skip"
SKIP_RETRY_DAYS = int(os.environ.get(
    "HOTMAIL_ARCHIVE_SKIP_RETRY_DAYS", "30"))
ARCHIVE_ROOT = "archive"          # well-known folder name
_ARCHIVE_ROOT_ID = None
MOVE_CHUNK = 20
SUBPROCESS_TIMEOUT = 300

# (sender-substrings, topic-path-under-Archive). First match wins.
RULES = [
    (["krungthai", "ktb.co.th"], "Finance/Bank-Statements"),
    (["kasikornbank"], "Finance/Bank-Statements"),
    (["ttbwealth", "ylggoldwallet", "ylgcorporation"],
     "Finance/Investments"),
    # broker research newsletters (card mail-research-retention-7d,
    # OPS-2211) — before the thanachartsec Notifications catch-all;
    # sender substrings, NOT domains, so eTrade confirmations on
    # thanachartsec.co.th keep their normal retention.
    (["researchttbw", "thanachartsec_research",
      "research@thanachartsec", "ka.enews@kasikornasset"],
     "Finance/Investments"),
    (["ktcrealprivileges", "clickktc"], "Notifications"),
    (["ktc.co.th"], "Finance/Bank-Statements"),
    (["ttbbank.com"], "Finance/Bank-Statements"),
    (["mea.or.th", "truecorp.co.th", "edoc@tks.co.th",
      "amazonaws", "aws.amazon", "invoicing@aws", "secureserver.net",
      "mwa.co.th", "godaddy"], "Finance/Receipts-Invoices"),
    (["nspsurfboards", "star-board", "ctlcomposite", "arc-thailand",
      "cobrainter", "hontecgroup"], "Work/Clients"),
    (["readyidc.com", "airinside"], "Work/Infrastructure"),
    (["github.com", "discord.com", "mxtoolbox.com", "apple.com",
      "accounts.google.com", "no-reply@google.com", "noreply@google.com",
      "eff.org", "noip.com", "grafana.com", "bloomberg.com",
      "huggingface.co", "instagram.com", "airbnb.com", "glama.ai",
      "etoro.com", "thanachartsec", "emailmarketing.uob",
      "monee.co.th", "seamoney.co.th"], "Notifications"),
]
DEFAULT_TOPIC = "General"

# Pure-noise sender domains — marketing/community digests with no
# actionable content. Mail from these is filed after NOISE_DAYS instead
# of AFTER_DAYS (card mail-notification-distillation, OPS-2019).
NOISE_DOMAINS = [
    "redditmail.com", "quora.com", "aliexpress.com", "ollama.com",
    "notices.dropbox.com", "outreach.impact.com", "investingmail.com",
    "enews-airfrance.com", "th.email.samsung.com", "notice.alibaba.com",
    "github.com",
]

# Research/report newsletter senders — substring match on the From
# address (card mail-research-retention-7d, OPS-2211). These are
# consumed by the market-report ingest (KNB-2210) and are safe to file
# after NOISE_DAYS; kept as senders, not domains, so transactional mail
# on the same domain (e.g. thanachartsec eTrade) keeps AFTER_DAYS.
NOISE_SENDERS = [
    "researchttbw",                 # ttb wealth research P.M. Strategy / Daily Research
    "thanachartsec_research",       # Thanachart Research P.M. Strategy
    "research@thanachartsec",       # Thanachart research alias
    "ka.enews@kasikornasset",       # KAsset weekly market report (dead since 2024-08)
]


def run_graph(args, timeout=SUBPROCESS_TIMEOUT):
    r = subprocess.run([sys.executable, str(GRAPH_PY), *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"hotmail-graph {' '.join(args[:1])} rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def load_skip():
    """{message_id: epoch} of ids whose last move failed — retried after
    SKIP_RETRY_DAYS. Store-level ErrorItemNotFound ghosts (PST-era items
    that GET fine but can't move) would otherwise consume the whole
    per-run cap forever."""
    try:
        return json.loads(SKIP_FILE.read_text())
    except Exception:
        return {}


def save_skip(skip):
    try:
        SKIP_FILE.write_text(json.dumps(skip))
    except OSError as e:
        print(f"  ! skip-file write failed: {e}", file=sys.stderr)


def skip_fresh(skip):
    now = datetime.now(timezone.utc).timestamp()
    horizon = now - SKIP_RETRY_DAYS * 86400
    return {i for i, ts in skip.items()
            if isinstance(ts, (int, float)) and ts > horizon}


def sender_of(m):
    return (((m.get("from") or {}).get("emailAddress") or {})
            .get("address") or "?").lower()


def is_noise_sender(sender):
    if any(n in sender for n in NOISE_SENDERS):
        return True
    domain = sender.rsplit("@", 1)[-1]
    return any(domain == d or domain.endswith("." + d)
               for d in NOISE_DOMAINS)


def topic_for(sender):
    for needles, topic in RULES:
        if any(n in sender for n in needles):
            return topic
    return DEFAULT_TOPIC


def dest_path(m):
    """Archive-relative folder path for a message."""
    return topic_for(sender_of(m))


def archive_root_id():
    """Real folder id of the well-known Archive folder (cached)."""
    global _ARCHIVE_ROOT_ID
    if _ARCHIVE_ROOT_ID:
        return _ARCHIVE_ROOT_ID
    out = run_graph(["mail-folder-list", "--json"])
    for f in json.loads(out):
        if f.get("displayName", "").lower() == "archive":
            _ARCHIVE_ROOT_ID = f["id"]
            return _ARCHIVE_ROOT_ID
    raise RuntimeError("Archive folder not found in mailbox")


def list_children(parent):
    out = run_graph(["mail-folder-list", "--parent", parent, "--json"])
    return {f["displayName"]: f["id"]
            for f in json.loads(out)}


def ensure_folder(path_under_archive, cache):
    """Resolve/create Archive/<path_under_archive>; returns folder id."""
    if path_under_archive in cache:
        return cache[path_under_archive]
    cur = archive_root_id()
    traversed = ""
    for part in path_under_archive.split("/"):
        traversed = f"{traversed}/{part}" if traversed else part
        kids = list_children(cur)
        if part in kids:
            cur = kids[part]
        else:
            parent_id = cur
            out = run_graph(["mail-folder-create", part,
                             "--parent", cur, "--json"])
            try:
                cur = json.loads(out)["id"]
            except Exception:
                # create raced or output unexpected — re-list children
                cur = list_children(parent_id)[part]
        cache[traversed] = cur
    cache[path_under_archive] = cur
    return cur


def init_skeleton():
    """Create the topic folders (no year levels — those appear on demand)."""
    cache = {}
    topics = sorted({t for _, t in RULES} | {DEFAULT_TOPIC})
    for t in topics:
        fid = ensure_folder(t, cache)
        print(f"  {t}: {fid[:24]}...")
    print(f"skeleton ready under Archive/ ({len(topics)} topics)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--init", action="store_true",
                    help="create folder skeleton only")
    args = ap.parse_args()

    if not GRAPH_PY.is_file():
        sys.exit(f"hotmail-graph.py not found at {GRAPH_PY}")
    if OFF_FILE.exists() and not args.init:
        print(f"off switch present: {OFF_FILE} — exiting")
        return 0

    if args.init:
        init_skeleton()
        return 0

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another archive run holds the lock — exiting")
        return 0

    skip = load_skip()
    fresh_skip = skip_fresh(skip)

    msgs = json.loads(run_graph(
        ["mail-list", "--read", "--older-than", str(AFTER_DAYS),
         "-n", str(FETCH_N), "--json"]))

    stale = []
    if STALE_UNREAD_DAYS > 0:
        stale = json.loads(run_graph(
            ["mail-list", "--unread", "--older-than",
             str(STALE_UNREAD_DAYS), "-n", str(FETCH_N), "--json"]))

    # noise fast-track: NOISE_DAYS..AFTER_DAYS window, noise senders only
    noise = []
    if 0 < NOISE_DAYS < AFTER_DAYS:
        win = json.loads(run_graph(
            ["mail-list", "--newer-than", str(AFTER_DAYS),
             "--older-than", str(NOISE_DAYS),
             "-n", str(FETCH_N), "--json"]))
        noise = [m for m in win if is_noise_sender(sender_of(m))]

    if not args.dry_run:
        # mark stale unread + noise-window unread read first — filed,
        # not deleted; batched.
        mark_ids = ([m["id"] for m in stale if m.get("id")]
                    + [m["id"] for m in noise
                       if m.get("id") and not m.get("isRead")])
        for i in range(0, len(mark_ids), MOVE_CHUNK):
            try:
                run_graph(["mail-mark-read",
                           *mark_ids[i:i + MOVE_CHUNK]], timeout=120)
            except Exception as e:
                print(f"  ! mark-read chunk failed: {e}",
                      file=sys.stderr)

    if not msgs and not stale and not noise:
        print(f"no archive candidates (read>{AFTER_DAYS}d, "
              f"stale-unread>{STALE_UNREAD_DAYS}d, "
              f"noise {NOISE_DAYS}-{AFTER_DAYS}d)")
        return 0

    candidates = [m for m in msgs + stale + noise
                  if m.get("id") not in fresh_skip]
    n_skipped = len(msgs) + len(stale) + len(noise) - len(candidates)
    if n_skipped:
        print(f"skip-list: {n_skipped} recent move-failures excluded "
              f"(retry after {SKIP_RETRY_DAYS}d)")

    by_dest = {}
    for m in candidates:
        by_dest.setdefault(dest_path(m), []).append(m)
    total = sum(len(v) for v in by_dest.values())
    print(f"candidates: {total} "
          f"(read>{AFTER_DAYS}d: {len(msgs)}, "
          f"stale-unread>{STALE_UNREAD_DAYS}d: {len(stale)}, "
          f"noise {NOISE_DAYS}-{AFTER_DAYS}d: {len(noise)})")
    for path in sorted(by_dest):
        print(f"  {path}: {len(by_dest[path])}")

    if args.dry_run:
        print("\nDRY-RUN — rerun without --dry-run to move "
              f"(cap {MAX_MOVES}/run).")
        return 0

    cache = {}
    moved = failed = chunk_failed = 0
    for path in sorted(by_dest):
        if moved >= MAX_MOVES:
            print(f"move cap {MAX_MOVES} reached — remaining "
                  "candidates wait for next run")
            break
        ids = [m["id"] for m in by_dest[path] if m.get("id")]
        ids = ids[:MAX_MOVES - moved]
        try:
            dest_id = ensure_folder(path, cache)
        except Exception as e:
            print(f"  ! folder ensure failed for {path}: {e}",
                  file=sys.stderr)
            failed += len(ids)
            continue
        for i in range(0, len(ids), MOVE_CHUNK):
            chunk = ids[i:i + MOVE_CHUNK]
            try:
                out = run_graph(
                    ["mail-move", *chunk, "--folder", dest_id, "--json"],
                    timeout=180)
                res = json.loads(out)
                moved += len(res.get("moved", []))
                bad = res.get("failed", [])
                failed += len(bad)
                now_ts = datetime.now(timezone.utc).timestamp()
                for bid in bad:
                    skip[bid] = now_ts
            except Exception as e:
                failed += len(chunk)
                chunk_failed += 1
                print(f"  ! move chunk failed ({path}): {e}",
                      file=sys.stderr)
            if (moved + failed) % 100 < MOVE_CHUNK:
                print(f"  progress: {moved + failed} "
                      f"(moved {moved}, failed {failed})")
    save_skip(skip)
    print(f"moved: {moved} | failed: {failed} "
          f"(chunk-level: {chunk_failed})")
    # per-id failures are recorded to the skip-list (known store-level
    # ghosts) — only chunk-level failures (folder/API errors) fail the
    # unit, so the timer doesn't alert on handled ghost retries.
    return 1 if chunk_failed else 0


if __name__ == "__main__":
    sys.exit(main())
