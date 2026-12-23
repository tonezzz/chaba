#!/usr/bin/env python3
"""gmail-mail-archive — auto-file old inbox mail out of the inbox.

Card OPS-1908 (gmail-auto-archive). Gmail mirror of
hotmail-mail-archive.py (OPS-1873). Gmail has labels, not folders, so
"archive" = remove the INBOX label (fully reversible — mail stays in
All Mail) plus apply an Archive/<Topic>[/YYYY] label for filing.

Passes per run:
  1. read mail older than AFTER_DAYS  -> remove INBOX, add topic label
  2. stale UNREAD older than STALE_UNREAD_DAYS (default 30, 0 disables)
     -> remove UNREAD+INBOX, add topic label (filed, never deleted)
  3. SHORT_FUSE senders older than SHORT_FUSE_DAYS (default 1) but
     younger than AFTER_DAYS -> same filing, short fuse (card
     netdata-mail-digest-lane — netdata.cloud alert mail is log-only,
     the digest job owns the label lifecycle)

Topic labels (first sender-substring match wins; flat, no year suffix —
years were collapsed 2026-12-07; search covers date filtering).
The RULES/NOISE_*/SHORT_FUSE_* tables below are being superseded by
docs/ssot/apps/ssot.apps.mail-triage.yml (card gmail-old-mail-triage-plan,
OPS-2680) — sender->tier/topic as data; loaders should prefer the SSOT
when present.

  krungthai|ktb.co.th|kasikornbank            -> Archive/Finance/Bank-Statements
  ttbwealth|ylggoldwallet|ylgcorporation       -> Archive/Finance/Investments
  researchttbw|research@thanachartsec|ka.enews@kasikornasset
                                             -> Archive/Finance/Investments
  mea.or.th|amazonaws|aws.amazon|invoicing@aws|secureserver.net|mwa.co.th|godaddy|payments-noreply@google|contabo
                                             -> Archive/Finance/Receipts-Invoices
  readyidc.com|cloudflare.com|airinside          -> Archive/Work/Infrastructure
  nspsurfboards|star-board|ctlcomposite|arc-thailand|cobrainter
                                             -> Archive/Work/Clients
  netdata.cloud                               -> Archive/Monitoring/Netdata
  github.com|accounts.google.com|account-security-noreply.microsoft.com|youtube.com|kaggle.com|quora.com|aliexpress.com|tradingview.com|meshy.ai|n8n.io|openrouter.ai|googlecommunityteam-noreply@google.com
                                             -> Archive/Notifications
  (unmatched)                                  -> Archive/General

Guards:
  - per-run cap GMAIL_ARCHIVE_MAX_MOVES (default 800) — backlog converges
  - off switch: touch ~/.config/gmail-mail-archive.off
  - flock /tmp/gmail-mail-archive.lock against overlapping runs
  - quota pacing: batchModify chunks of 500 with sleeps (per-user-per-
    minute limits are tight — a 429 backs off inside gmail.py api())

Usage:
  gmail-mail-archive.py --dry-run     # classify + report, change nothing
  gmail-mail-archive.py               # apply (job mode)

Env: CHABA_REPO, GMAIL_PY, GMAIL_ARCHIVE_AFTER_DAYS (30),
     GMAIL_ARCHIVE_STALE_UNREAD_DAYS (30), GMAIL_ARCHIVE_MAX_MOVES (800),
     GMAIL_ARCHIVE_FETCH_N (5000), GMAIL_ARCHIVE_SHORT_FUSE_DAYS (1).
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
AFTER_DAYS = int(os.environ.get("GMAIL_ARCHIVE_AFTER_DAYS", "30"))
STALE_UNREAD_DAYS = int(os.environ.get(
    "GMAIL_ARCHIVE_STALE_UNREAD_DAYS", "30"))
MAX_MOVES = int(os.environ.get("GMAIL_ARCHIVE_MAX_MOVES", "800"))
FETCH_N = int(os.environ.get("GMAIL_ARCHIVE_FETCH_N", "5000"))
NOISE_DAYS = int(os.environ.get("GMAIL_ARCHIVE_NOISE_DAYS", "7"))
SHORT_FUSE_DAYS = int(os.environ.get(
    "GMAIL_ARCHIVE_SHORT_FUSE_DAYS", "1"))
OFF_FILE = HOME / ".config" / "gmail-mail-archive.off"
LOCK_FILE = "/tmp/gmail-mail-archive.lock"
CHUNK = 500

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

# (sender-substrings, topic-path-under-Archive/). First match wins.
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
    (["ktc.co.th", "ttbbank.com"], "Finance/Bank-Statements"),
    (["mea.or.th", "truecorp.co.th", "edoc@tks.co.th",
      "amazonaws", "aws.amazon", "invoicing@aws", "secureserver.net",
      "mwa.co.th", "godaddy", "payments-noreply@google",
      "cloudplatform-noreply", "contabo"], "Finance/Receipts-Invoices"),
    (["nspsurfboards", "star-board", "ctlcomposite", "arc-thailand",
      "cobrainter", "hontecgroup"], "Work/Clients"),
    (["readyidc.com", "cloudflare.com", "airinside"],
     "Work/Infrastructure"),
    # netdata.cloud alert mail -> own digest lane (card
    # netdata-mail-digest-lane). Must precede the Notifications
    # catch-all; gmail-netdata-digest.py reads this label.
    (["netdata.cloud"], "Monitoring/Netdata"),
    (["github.com", "accounts.google.com",
      "account-security-noreply.microsoft.com", "youtube.com",
      "kaggle.com", "quora.com", "aliexpress.com", "tradingview.com",
      "meshy.ai", "n8n.io", "openrouter.ai", "discord.com",
      "mxtoolbox.com", "apple.com", "eff.org", "noip.com",
      "grafana.com", "bloomberg.com", "huggingface.co", "instagram.com",
      "airbnb.com", "glama.ai", "etoro.com", "thanachartsec",
      "emailmarketing.uob", "monee.co.th", "seamoney.co.th",
      "googlecommunityteam-noreply@google.com"], "Notifications"),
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

# Research/report newsletter senders — joined into the server-side
# from:{...} OR-group (card mail-research-retention-7d, OPS-2211).
# Sender substrings, not domains, so transactional mail on the same
# domain (e.g. thanachartsec eTrade) keeps AFTER_DAYS retention.
NOISE_SENDERS = [
    "researchttbw",                 # ttb wealth research P.M. Strategy / Daily Research
    "thanachartsec_research",       # Thanachart Research P.M. Strategy
    "research@thanachartsec",       # Thanachart research alias
    "ka.enews@kasikornasset",       # KAsset weekly market report (dead since 2024-08)
]

# Short-fuse senders — filed after SHORT_FUSE_DAYS instead of
# NOISE_DAYS/AFTER_DAYS. Card netdata-mail-digest-lane: netdata.cloud
# alert mail is log-only (the gmail-netdata-digest job digests the
# Archive/Monitoring/Netdata label), so a ~1d fuse is safe and keeps
# the inbox clean ahead of the daily digest.
SHORT_FUSE_SENDERS = [
    "netdata.cloud",
]


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def sender_of_meta(meta):
    return (headers_of(meta).get("from") or "?").lower()


def topic_for(sender):
    for needles, topic in RULES:
        if any(n in sender for n in needles):
            return topic
    return DEFAULT_TOPIC


def label_path(meta):
    """Full Gmail label name for a message metadata record."""
    return f"Archive/{topic_for(sender_of_meta(meta))}"


def fetch_meta(ids):
    """metadataHeaders fetch for classification; {} on failure.
    Threaded (4 workers) — Gmail quota is per-user-per-second (~250
    units), metadata GETs cost ~5 units, so ~12 req/s stays far under."""
    from concurrent.futures import ThreadPoolExecutor

    def one(mid):
        try:
            return gmail.api("GET", f"messages/{mid}", {
                "format": "metadata",
                "metadataHeaders": ["From", "Date"]})
        except SystemExit as e:
            print(f"  ! metadata fetch failed {mid}: {e}",
                  file=sys.stderr)
            return None

    out = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for m in ex.map(one, ids):
            if m:
                out.append(m)
    return out


def ensure_labels(names):
    """Return {name: id}; create missing labels."""
    existing = {l["name"]: l["id"]
                for l in gmail.api("GET", "labels").get("labels", [])}
    for n in names:
        if n not in existing:
            r = gmail.api("POST", "labels", body={
                "name": n,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show"})
            existing[n] = r["id"]
            print(f"  + label {n}")
    return existing


def collect_ids(query, cap):
    params = {"q": query, "maxResults": 500}
    ids = []
    while len(ids) < cap:
        resp = gmail.api("GET", "messages", params)
        ids += [m["id"] for m in resp.get("messages", [])]
        tok = resp.get("nextPageToken")
        if not tok:
            break
        params["pageToken"] = tok
        time.sleep(0.2)
    return ids[:cap]


def batch_modify(by_label_ids, stale):
    """by_label_ids: {label_name: [ids]}; stale: ids needing UNREAD removed."""
    label_ids = ensure_labels(list(by_label_ids))
    stale_set = set(stale)
    for lname, ids in sorted(by_label_ids.items()):
        lid = label_ids[lname]
        done = 0
        for i in range(0, len(ids), CHUNK):
            chunk = ids[i:i + CHUNK]
            # split each chunk on stale-ness so UNREAD removal is exact
            for sub, rem in (
                    ([m for m in chunk if m in stale_set],
                     ["INBOX", "UNREAD"]),
                    ([m for m in chunk if m not in stale_set],
                     ["INBOX"])):
                if not sub:
                    continue
                gmail.api("POST", "messages/batchModify", body={
                    "ids": sub, "addLabelIds": [lid],
                    "removeLabelIds": rem})
                time.sleep(0.4)
            done = min(i + CHUNK, len(ids))
            print(f"  {lname}: {done}/{len(ids)}", flush=True)
        # loop tail prints once per chunk already


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not GMAIL_PY.is_file():
        sys.exit(f"gmail.py not found at {GMAIL_PY}")
    if OFF_FILE.exists():
        print(f"off switch present: {OFF_FILE} — exiting")
        return 0

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another archive run holds the lock — exiting")
        return 0

    read_ids = collect_ids(
        f"in:inbox -is:unread older_than:{AFTER_DAYS}d", FETCH_N)
    stale_ids = []
    if STALE_UNREAD_DAYS > 0:
        stale_ids = collect_ids(
            f"in:inbox is:unread older_than:{STALE_UNREAD_DAYS}d",
            FETCH_N)

    # noise fast-track: NOISE_DAYS..AFTER_DAYS window, noise senders
    # only — sender filter runs server-side via from:{...} OR-group.
    noise_ids = []
    if 0 < NOISE_DAYS < AFTER_DAYS:
        ors = " ".join(f"from:{d}" for d in NOISE_DOMAINS + NOISE_SENDERS)
        noise_ids = collect_ids(
            f"in:inbox newer_than:{AFTER_DAYS}d "
            f"older_than:{NOISE_DAYS}d {{{ors}}}", FETCH_N)

    # short-fuse fast-track: SHORT_FUSE_DAYS..AFTER_DAYS window for
    # SHORT_FUSE_SENDERS — same filing semantics as noise, tighter fuse.
    short_ids = []
    if 0 < SHORT_FUSE_DAYS < AFTER_DAYS:
        ors = " ".join(f"from:{s}" for s in SHORT_FUSE_SENDERS)
        short_ids = collect_ids(
            f"in:inbox newer_than:{AFTER_DAYS}d "
            f"older_than:{SHORT_FUSE_DAYS}d {{{ors}}}", FETCH_N)

    all_ids = list(dict.fromkeys(
        read_ids + stale_ids + noise_ids + short_ids))
    if not all_ids:
        print(f"no archive candidates (read>{AFTER_DAYS}d, "
              f"stale-unread>{STALE_UNREAD_DAYS}d, "
              f"noise {NOISE_DAYS}-{AFTER_DAYS}d, "
              f"short-fuse {SHORT_FUSE_DAYS}-{AFTER_DAYS}d)")
        return 0

    # metadata fetch is the expensive step (1 GET/msg) — bound it to
    # ~2 runs' worth; the remainder is picked up next run.
    meta_cap = MAX_MOVES * 2
    skipped = max(0, len(all_ids) - meta_cap)
    fetch_ids = all_ids[:meta_cap]
    if skipped:
        print(f"metadata cap {meta_cap}: {skipped} candidates deferred "
              "to next run")

    metas = fetch_meta(fetch_ids)
    # noise- and short-fuse-window unread get UNREAD removed too —
    # filed, not deleted
    fast_set = set(noise_ids) | set(short_ids)
    stale_set = set(stale_ids)
    for m in metas:
        if (m.get("id") in fast_set
                and "UNREAD" in (m.get("labelIds") or [])):
            stale_set.add(m["id"])
    by_label = {}
    for m in metas:
        mid = m.get("id")
        if not mid:
            continue
        by_label.setdefault(label_path(m), []).append(mid)

    total = sum(len(v) for v in by_label.values())
    print(f"candidates: {total} "
          f"(ids collected: {len(all_ids)}, meta fetched: {len(metas)}, "
          f"read>{AFTER_DAYS}d: {len(read_ids)}, "
          f"stale-unread>{STALE_UNREAD_DAYS}d: {len(stale_ids)}, "
          f"noise {NOISE_DAYS}-{AFTER_DAYS}d: {len(noise_ids)}, "
          f"short-fuse {SHORT_FUSE_DAYS}-{AFTER_DAYS}d: "
          f"{len(short_ids)})")
    for path in sorted(by_label):
        print(f"  {path}: {len(by_label[path])}")

    if args.dry_run:
        print("\nDRY-RUN — rerun without --dry-run to apply "
              f"(cap {MAX_MOVES}/run).")
        return 0

    # apply move cap across labels in sorted order (deterministic)
    moved = 0
    todo = {}
    for path in sorted(by_label):
        ids = by_label[path][:max(0, MAX_MOVES - moved)]
        if ids:
            todo[path] = ids
        moved += len(ids)
        if moved >= MAX_MOVES:
            print(f"move cap {MAX_MOVES} reached — remaining "
                  "candidates wait for next run")
            break
    try:
        batch_modify(todo, stale_set)
    except SystemExit as e:
        print(f"  ! batchModify failed mid-run: {e}", file=sys.stderr)
        return 1
    print(f"applied: {moved} messages filed under Archive/* labels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
