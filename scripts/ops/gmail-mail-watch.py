#!/usr/bin/env python3
"""gmail-mail-watch — TG digest for flagged unread Gmail mail + ephemeral archive.

Gmail mirror of hotmail-mail-watch.py (card
mail-notification-distillation, OPS-2019). Polls unread inbox messages
via scripts/gmail.py (Gmail API, ~/.config/secrets/ada-gmail-token.json),
classifies them, and pushes ONE board_notify digest per PUSH_INTERVAL_S
window — flagged mail is reported once (seen-id state) and then marked
read (UNREAD label removed; mail stays in inbox), so the unread list
stays meaningful. A failed push leaves ids unseen+unread and retries.

Ephemeral senders (OTP/login codes — useless within minutes) are
archived immediately: INBOX+UNREAD labels removed, no digest, no state.

Flagged buckets (v1 rules, extend FLAG_RULES as needed):
  ci-failures  sender *@github.com + subject ~ fail|error|❌
  security     google/microsoft account-security senders +
               subject ~ security|sign-in|verify|code|alert
Everything else unread is counted but never pushed or marked.

Netdata Cloud alert mail (no-reply@netdata.cloud) bypasses the digest
entirely: it is filed straight to Archive/Monitoring/Netdata (INBOX +
UNREAD off) for the gmail-netdata-digest job — card
netdata-mail-digest-lane. Alert mail is log-only; the hourly
gmail-netdata-hygiene job on idc03 is the all-mail backstop and the
daily gmail-mail-archive short-fuse is the last resort.

State: ~/.local/state/gmail-mail-watch.json  {"seen": [...], "last_push": ts, "last_run": ts}
Off switch: touch ~/.config/gmail-mail-watch.off  (each tick exits silently)

Env overrides: GMAIL_MAIL_WATCH_STATE, GMAIL_MAIL_WATCH_OFF_FILE,
GMAIL_MAIL_WATCH_INTERVAL_S (digest min spacing, default 3600),
GMAIL_MAIL_WATCH_FETCH_N (unread fetch cap, default 200),
GMAIL_PY (script path), CHABA_REPO (repo root for gmail.py).
Board notify env (BOARD_NOTIFY_CHANNEL=tg, BOARD_NOTIFY_TG_CHAT_ID, ...)
comes from the systemd unit — see ssot.jobs.yml gmail-mail-watch.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
STATE = Path(os.environ.get(
    "GMAIL_MAIL_WATCH_STATE",
    HOME / ".local/state/gmail-mail-watch.json"))
OFF_FILE = Path(os.environ.get(
    "GMAIL_MAIL_WATCH_OFF_FILE",
    HOME / ".config/gmail-mail-watch.off"))
FETCH_N = int(os.environ.get("GMAIL_MAIL_WATCH_FETCH_N", "200"))
PUSH_INTERVAL_S = int(os.environ.get("GMAIL_MAIL_WATCH_INTERVAL_S", "3600"))
MAX_SEEN = 500
MAX_LINES_PER_BUCKET = 5

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "board"))
import board_notify  # noqa: E402

# Ephemeral senders — OTP/login codes; archived on sight, never digested.
EPHEMERAL_SENDERS = [
    "notify.cloudflare.com",
]

# Netdata Cloud alert mail — filed to the digest lane's label on sight
# (card netdata-mail-digest-lane), never counted/digested here.
NETDATA_DOMAIN = "netdata.cloud"
NETDATA_LABEL = "Archive/Monitoring/Netdata"
_netdata_label_id = None

# (bucket label, sender regex, subject regex, re flags) — first match wins.
FLAG_RULES = [
    ("CI failures", r"github\.com$", r"fail|error|❌", re.I),
    ("Security", r"accounts\.google\.com$|accountprotection|"
     r"notify\.cloudflare\.com$|github\.com$",
     r"security|sign-in|verify|code|alert|token", re.I),
]


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def sender_of(msg):
    fr = headers_of(msg).get("from", "")
    m = re.search(r"[\w.\-+%]+@[\w.\-]+", fr)
    return (m.group(0) if m else fr).lower()


def is_ephemeral(sender):
    domain = sender.rsplit("@", 1)[-1]
    return any(domain == d or domain.endswith("." + d)
               for d in EPHEMERAL_SENDERS)


def is_netdata(sender):
    domain = sender.rsplit("@", 1)[-1]
    return domain == NETDATA_DOMAIN or domain.endswith("." + NETDATA_DOMAIN)


def netdata_label_id():
    """id of Archive/Monitoring/Netdata, creating the label tree if
    needed (Gmail auto-creates parents on label create)."""
    global _netdata_label_id
    if _netdata_label_id:
        return _netdata_label_id
    for l in gmail.api("GET", "labels").get("labels", []):
        if l.get("name") == NETDATA_LABEL:
            _netdata_label_id = l["id"]
            return _netdata_label_id
    r = gmail.api("POST", "labels", body={
        "name": NETDATA_LABEL,
        "labelListVisibility": "labelShow",
        "messageListVisibility": "show"})
    _netdata_label_id = r["id"]
    return _netdata_label_id


def file_netdata(ids):
    """INBOX+UNREAD off + digest label on — alert mail is log-only,
    gmail-netdata-digest owns the lifecycle from the label."""
    if not ids:
        return 0
    try:
        lid = netdata_label_id()
    except SystemExit as e:
        print(f"gmail-mail-watch: netdata label ensure failed: {e}",
              file=sys.stderr)
        return 0
    done = 0
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        try:
            gmail.api("POST", "messages/batchModify", body={
                "ids": chunk, "addLabelIds": [lid],
                "removeLabelIds": ["INBOX", "UNREAD"]})
            done += len(chunk)
        except SystemExit as e:
            print(f"gmail-mail-watch: netdata file failed: {e}",
                  file=sys.stderr)
        time.sleep(0.4)
    return done


def classify(msg):
    """-> bucket label or None (unflagged)."""
    sender = sender_of(msg)
    subject = headers_of(msg).get("subject") or ""
    for label, s_re, subj_re, flags in FLAG_RULES:
        if re.search(s_re, sender, flags) and \
                re.search(subj_re, subject, flags):
            return label
    return None


def fetch_unread():
    """metadata records for unread inbox, newest first. Raises on failure."""
    params = {"q": "in:inbox is:unread", "maxResults": FETCH_N}
    ids = []
    while len(ids) < FETCH_N:
        resp = gmail.api("GET", "messages", params)
        ids += [m["id"] for m in resp.get("messages", [])]
        tok = resp.get("nextPageToken")
        if not tok:
            break
        params["pageToken"] = tok

    def one(mid):
        try:
            return gmail.api("GET", f"messages/{mid}", {
                "format": "metadata",
                "metadataHeaders": ["From", "Subject", "Date"]})
        except SystemExit as e:
            print(f"gmail-mail-watch: meta fetch failed {mid}: {e}",
                  file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=4) as ex:
        return [m for m in ex.map(one, ids[:FETCH_N]) if m]


def batch_remove(ids, remove):
    """remove label ids from messages in 500-id chunks."""
    for i in range(0, len(ids), 500):
        gmail.api("POST", "messages/batchModify", body={
            "ids": ids[i:i + 500], "removeLabelIds": remove})
        time.sleep(0.4)


def archive_ephemeral(ids):
    """INBOX+UNREAD off — mail stays in All Mail (fully reversible)."""
    if not ids:
        return True
    try:
        batch_remove(ids, ["INBOX", "UNREAD"])
        return True
    except SystemExit as e:
        print(f"gmail-mail-watch: ephemeral archive failed: {e}",
              file=sys.stderr)
        return False


def mark_read(ids):
    """UNREAD off only — flagged mail stays in inbox, just read."""
    if not ids:
        return True
    try:
        batch_remove(ids, ["UNREAD"])
        return True
    except SystemExit as e:
        print(f"gmail-mail-watch: mark-read failed: {e}",
              file=sys.stderr)
        return False


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"seen": [], "last_push": None}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE)


def digest_title(flagged, n_ephemeral):
    buckets = {}
    for label, _ in flagged:
        buckets[label] = buckets.get(label, 0) + 1
    summary = ", ".join(f"{n} {b}" for b, n in sorted(buckets.items()))
    eph = f", {n_ephemeral} ephemeral archived" if n_ephemeral else ""
    return f"Gmail: {len(flagged)} flagged unread ({summary}{eph})"


def digest_body(new_flagged, total_unread, n_ephemeral):
    lines = [f"Unread inbox: {total_unread} (fetch cap {FETCH_N})"]
    if n_ephemeral:
        lines.append(f"Ephemeral (access codes etc.) archived: "
                     f"{n_ephemeral}")
    by_bucket = {}
    for label, msg in new_flagged:
        by_bucket.setdefault(label, []).append(msg)
    for label, msgs in by_bucket.items():
        lines.append(f"\n{label}:")
        for m in msgs[:MAX_LINES_PER_BUCKET]:
            subj = (headers_of(m).get("subject") or "(no subject)")[:90]
            lines.append(f"  • {subj} — {sender_of(m)}")
        if len(msgs) > MAX_LINES_PER_BUCKET:
            lines.append(f"  … +{len(msgs) - MAX_LINES_PER_BUCKET} more")
    return "\n".join(lines)


def main():
    if OFF_FILE.exists():
        return 0
    if not GMAIL_PY.is_file():
        print(f"gmail-mail-watch: {GMAIL_PY} missing", file=sys.stderr)
        return 1
    try:
        msgs = fetch_unread()
    except Exception as e:
        print(f"gmail-mail-watch: fetch failed: {e}", file=sys.stderr)
        return 1

    state = load_state()
    seen = set(state.get("seen") or [])
    last_push = float(state.get("last_push") or 0)

    ephemeral_ids, flagged, flagged_new = [], [], []
    netdata_ids = []
    for m in msgs:
        mid = m.get("id")
        sender = sender_of(m)
        if is_netdata(sender):
            if mid:
                netdata_ids.append(mid)
            continue
        if is_ephemeral(sender):
            if mid:
                ephemeral_ids.append(mid)
            continue
        label = classify(m)
        if not label:
            continue
        flagged.append((label, m))
        if mid not in seen:
            flagged_new.append((label, m))

    n_ephemeral = 0
    if ephemeral_ids:
        if archive_ephemeral(ephemeral_ids):
            n_ephemeral = len(ephemeral_ids)

    n_netdata = file_netdata(netdata_ids)

    pushed = False
    if flagged_new:
        now = time.time()
        if now - last_push >= PUSH_INTERVAL_S:
            ok = board_notify.send(
                digest_title(flagged_new, n_ephemeral),
                digest_body(flagged_new, len(msgs), n_ephemeral))
            if ok:
                pushed = True
                state["last_push"] = now
                seen |= {m.get("id") for _, m in flagged_new
                         if m.get("id")}
            else:
                print("gmail-mail-watch: push failed — ids stay "
                      "unseen/unread, retry next tick", file=sys.stderr)
        else:
            wait = int(PUSH_INTERVAL_S - (now - last_push))
            print(f"gmail-mail-watch: deferred {len(flagged_new)} new "
                  f"flagged, next digest in ~{wait}s")

    # Every flagged message already delivered (in seen) gets marked
    # read — reported-once mail leaves the unread list. Undelivered
    # flagged_new (push failed or deferred) stays unread for next tick.
    to_mark = [m.get("id") for _, m in flagged
               if m.get("id") in seen]
    if to_mark:
        mark_read(to_mark)

    state["seen"] = sorted(seen)[-MAX_SEEN:]
    state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_state(state)

    print(f"gmail-mail-watch: {'pushed' if pushed else 'no-push'} "
          f"({len(flagged_new)} new flagged of {len(flagged)} flagged, "
          f"{n_ephemeral} ephemeral archived, {n_netdata} netdata filed, "
          f"{len(msgs)} unread, {len(to_mark)} marked read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
