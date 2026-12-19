#!/usr/bin/env python3
"""gmail-netdata-hygiene — keep Netdata Cloud alert mail out of the inbox.

Netdata Cloud alert mail (no-reply@netdata.cloud) floods the inbox
(multiple/hour during incidents). This job, run hourly by
gmail-netdata-hygiene.timer on idc03:

  1. ensures a Gmail label "Netdata" exists
  2. labels new mail from the sender, removes INBOX+UNREAD
     (lands in the Archive/Monitoring/Netdata label, stays in All Mail)
  3. trashes label:Archive/Monitoring/Netdata mail older than RETENTION_DAYS (default 7)

Uses scripts/gmail.py (Gmail API, ~/.config/secrets/ada-gmail-token.json,
scopes gmail.readonly + gmail.modify — labels.create/batchModify/trash
all covered).
"""
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(os.environ.get("CHABA_REPO", Path.home() / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
SENDER = os.environ.get("NETDATA_SENDER", "no-reply@netdata.cloud")
LABEL = os.environ.get("NETDATA_LABEL", "Archive/Monitoring/Netdata")
RETENTION_DAYS = int(os.environ.get("NETDATA_RETENTION_DAYS", "7"))
MAX_PER_RUN = int(os.environ.get("NETDATA_MAX_PER_RUN", "300"))
LOG = Path(os.environ.get(
    "NETDATA_HYGIENE_LOG",
    Path.home() / ".local/state/gmail-netdata-hygiene.log"))

spec = importlib.util.spec_from_file_location("gmail", GMAIL_PY)
gmail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gmail)


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def ensure_label():
    labels = gmail.api("GET", "labels", {"maxResults": 200})
    for l in labels.get("labels", []):
        if l.get("name") == LABEL:
            return l["id"]
    created = gmail.api("POST", "labels", body={
        "name": LABEL,
        "labelListVisibility": "labelShow",
        "messageListVisibility": "show"})
    log(f"created label {LABEL!r} -> {created.get('id')}")
    return created["id"]


def label_new(lid):
    msgs = gmail.api_list("messages", {
        "q": f"from:{SENDER} newer_than:2d",
        "maxResults": MAX_PER_RUN})
    todo = []
    for m in msgs:
        full = gmail.api("GET", f"messages/{m['id']}",
                         {"format": "minimal", "fields": "labelIds"})
        labs = set(full.get("labelIds", []))
        if lid not in labs:
            todo.append(m["id"])
    for i in range(0, len(todo), 1000):
        chunk = todo[i:i + 1000]
        gmail.api("POST", "messages/batchModify", body={
            "ids": chunk, "addLabelIds": [lid],
            "removeLabelIds": ["INBOX", "UNREAD"]})
    log(f"label sweep: {len(msgs)} found, {len(todo)} moved to {LABEL!r}")
    return len(todo)


def trash_old(lid):
    msgs = gmail.api_list("messages", {
        "q": f'label:"{LABEL}" older_than:{RETENTION_DAYS}d',
        "maxResults": MAX_PER_RUN})
    n = 0
    for m in msgs:
        try:
            gmail.api("POST", f"messages/{m['id']}/trash")
            n += 1
        except SystemExit as e:
            log(f"trash {m['id']} failed: {e}")
        if n >= MAX_PER_RUN:
            break
    log(f"retention: trashed {n} of {len(msgs)} older than {RETENTION_DAYS}d")
    return n


def main():
    lid = ensure_label()
    moved = label_new(lid)
    trashed = trash_old(lid)
    log(f"done: moved={moved} trashed={trashed}")


if __name__ == "__main__":
    main()
