#!/usr/bin/env python3
"""mail-finance-digest — weekly bank/spend/receipt mail digest.

Card mail-notification-distillation (OPS-2019) follow-up. Once a week
scans BOTH inboxes (gmail + hotmail) for finance-sender mail from the
last WINDOW_DAYS, compiles ONE board_notify digest grouped by kind
(Statements / Receipts & invoices / Alerts & confirmations / Other),
then marks the mailed items read — they stay in the inbox until the
daily archive jobs file them under Archive/Finance/* at 30d (or 7d
noise rule where applicable). The digest is the review surface; the
raw mails become redundant.

Deliberately excluded: ttbwealth research newsletters (read-when-you-
want mail, not spend records) and security alerts (hourly watch
already digests those).

Sender match = substring on the From address (covers subdomains and
noreply localparts like payments-noreply@google.com).

State: ~/.local/state/mail-finance-digest.json {"done": {"<prov>:<id>": ts}}
Off switch: touch ~/.config/mail-finance-digest.off

Env: CHABA_REPO, GMAIL_PY, HOTMAIL_GRAPH_PY,
     MAIL_FINANCE_DIGEST_WINDOW_D (8), MAIL_FINANCE_DIGEST_STATE,
     MAIL_FINANCE_DIGEST_OFF_FILE,
     BOARD_NOTIFY_* (channel env from the systemd unit).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
WINDOW_D = float(os.environ.get("MAIL_FINANCE_DIGEST_WINDOW_D", "8"))
STATE = Path(os.environ.get(
    "MAIL_FINANCE_DIGEST_STATE",
    HOME / ".local/state/mail-finance-digest.json"))
OFF_FILE = Path(os.environ.get(
    "MAIL_FINANCE_DIGEST_OFF_FILE",
    HOME / ".config/mail-finance-digest.off"))
MAX_STATE = 2000
MAX_LINES = 60
SUBPROCESS_TIMEOUT = 180

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "board"))
import board_notify  # noqa: E402

# Finance senders — banks, payments, receipts, billing. Substring match
# on the From address. ttbwealth deliberately absent (research mail).
FINANCE_SENDERS = [
    "krungthai.com", "ktc.co.th", "kasikornbank.com", "scb.co.th",
    "ylgcorporation.co.th", "ylggoldwallet", "truecorp.co.th",
    "mea.or.th", "mwa.co.th", "secureserver.net", "link.com",
    "stripe.com", "mail.anthropic.com", "readyidc.com",
    "amazonaws.com", "aws.amazon.com", "invoicing@aws",
    "payments-noreply@google", "cloudplatform-noreply", "godaddy",
    "monee.co.th",
]

# bucket order matters — first match wins
BUCKETS = [
    ("Statements",
     r"statement|ใบแจ้งยอด|รายวัน|daily", re.I),
    ("Receipts & invoices",
     r"receipt|invoice|billing|ใบเสร็จ|ใบกำกับ|e-tax|tax invoice|"
     r"payment|ชำระ|ชำระเงิน", re.I),
    ("Alerts & confirmations",
     r"login|alert|sign-in|otp|verify|ยืนยัน|แจ้ง|เข้าสู่ระบบ|"
     r"confirm|สำเร็จ", re.I),
]


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def is_finance(sender):
    s = sender.lower()
    return any(d in s for d in FINANCE_SENDERS)


def bucket_of(subject):
    for name, rx, flags in BUCKETS:
        if re.search(rx, subject or "", flags):
            return name
    return "Other"


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"done": {}}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    done = state.get("done", {})
    if len(done) > MAX_STATE:
        keep = sorted(done.items(), key=lambda kv: -kv[1])[:MAX_STATE]
        state["done"] = dict(keep)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE)


def gmail_finance_msgs(cutoff):
    """Finance mail in gmail inbox within window -> normalized rows."""
    ids, tok = [], None
    while True:
        params = {"q": "in:inbox newer_than:"
                  f"{int(WINDOW_D * 24 + 24)}h", "maxResults": 500}
        if tok:
            params["pageToken"] = tok
        resp = gmail.api("GET", "messages", params)
        ids += [m["id"] for m in resp.get("messages", [])]
        tok = resp.get("nextPageToken")
        if not tok:
            break

    def one(mid):
        try:
            return gmail.api("GET", f"messages/{mid}", {
                "format": "metadata",
                "metadataHeaders": ["From", "Subject", "Date"]})
        except SystemExit:
            return None

    rows = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for m in ex.map(one, ids):
            if not m:
                continue
            hdrs = headers_of(m)
            sender = hdrs.get("from", "")
            if not is_finance(sender):
                continue
            try:
                dt = datetime.strptime(
                    hdrs.get("date", "")[:31], "%a, %d %b %Y %H:%M:%S %z")
            except Exception:
                dt = None
            if dt and dt < cutoff:
                continue
            rows.append({"provider": "gmail", "id": m.get("id"),
                         "sender": sender, "subject":
                         hdrs.get("subject", ""),
                         "date": hdrs.get("date", "")[:16],
                         "bucket": bucket_of(hdrs.get("subject", ""))})
    return rows


def hotmail_finance_msgs(cutoff):
    """Finance mail in hotmail inbox within window -> normalized rows."""
    r = subprocess.run(
        [sys.executable, str(GRAPH_PY), "mail-list",
         "--folder", "inbox", "-n", "1000", "--json"],
        capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
    if r.returncode != 0:
        raise RuntimeError(f"hotmail-graph rc={r.returncode}: "
                           f"{(r.stderr or r.stdout).strip()[-200:]}")
    rows = []
    for m in json.loads(r.stdout):
        sender = (((m.get("from") or {}).get("emailAddress") or {})
                  .get("address") or "")
        if not is_finance(sender):
            continue
        try:
            dt = datetime.fromisoformat(
                (m.get("receivedDateTime") or "")
                .replace("Z", "+00:00"))
        except Exception:
            continue
        if dt < cutoff:
            continue
        subj = m.get("subject") or ""
        rows.append({"provider": "hotmail", "id": m.get("id"),
                     "sender": sender, "subject": subj,
                     "date": (m.get("receivedDateTime") or "")[:16],
                     "bucket": bucket_of(subj)})
    return rows


def gmail_mark_read(ids):
    for i in range(0, len(ids), 500):
        gmail.api("POST", "messages/batchModify", body={
            "ids": ids[i:i + 500], "removeLabelIds": ["UNREAD"]})
        time.sleep(0.4)


def hotmail_mark_read(ids):
    for i in range(0, len(ids), 50):
        r = subprocess.run(
            [sys.executable, str(GRAPH_PY), "mail-mark-read",
             *ids[i:i + 50]],
            capture_output=True, text=True,
            timeout=SUBPROCESS_TIMEOUT)
        if r.returncode != 0:
            print(f"  ! hotmail mark-read failed: "
                  f"{(r.stderr or r.stdout).strip()[-200:]}",
                  file=sys.stderr)


def digest_body(rows):
    lines = [f"Finance mail, last {WINDOW_D:.0f}d — {len(rows)} items "
             f"(marked read; archive jobs file them at 30d)"]
    by_bucket = {}
    for r in rows:
        by_bucket.setdefault(r["bucket"], []).append(r)
    order = [b for b, _, _ in BUCKETS] + ["Other"]
    shown = 0
    for b in order:
        msgs = sorted(by_bucket.get(b, []),
                      key=lambda r: r.get("date") or "")
        if not msgs:
            continue
        lines.append(f"\n{b} ({len(msgs)}):")
        for r in msgs:
            if shown >= MAX_LINES:
                lines.append("  … (truncated)")
                return "\n".join(lines)
            shown += 1
            lines.append(f"  • {r.get('date', '')[:10]} "
                         f"{r['subject'][:70]} — {r['sender'][:40]}")
    return "\n".join(lines)


def main():
    # MIGRATED (card digest-engine-multi-source, tenant 4): this job now
    # runs as digest-engine source `mail-finance`
    # (scripts/ops/digest_sources/mail_finance.py) which reuses the
    # functions above. Delegate so manual runs share the engine's
    # flock, ~/.local/state/digest-engine/ state and email+TG delivery —
    # the code below is kept as the inert reference impl.
    os.execv(sys.executable, [
        sys.executable,
        str(Path(__file__).resolve().parent / "digest-engine.py"),
        "--source", "mail-finance", *sys.argv[1:]])
    if OFF_FILE.exists():
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=WINDOW_D)
    state = load_state()
    done = state.setdefault("done", {})

    rows = []
    for prov, fetcher in (("gmail", gmail_finance_msgs),
                          ("hotmail", hotmail_finance_msgs)):
        try:
            rows += fetcher(cutoff)
        except Exception as e:
            print(f"mail-finance-digest: {prov} fetch failed: {e}",
                  file=sys.stderr)

    fresh = []
    for r in rows:
        key = f"{r['provider']}:{r['id']}"
        if r.get("id") and key not in done:
            done[key] = time.time()
            fresh.append(r)

    if not fresh:
        print("mail-finance-digest: no new finance mail in window")
        save_state(state)
        return 0

    title = (f"Mail finance digest — {len(fresh)} items "
             f"({WINDOW_D:.0f}d, gmail+hotmail)")
    ok = board_notify.send(title, digest_body(fresh))
    if not ok:
        # unmark so next run retries the whole set
        for r in fresh:
            done.pop(f"{r['provider']}:{r['id']}", None)
        print("mail-finance-digest: push failed — will retry",
              file=sys.stderr)
        save_state(state)
        return 1

    gmail_ids = [r["id"] for r in fresh
                 if r["provider"] == "gmail" and r.get("id")]
    hotmail_ids = [r["id"] for r in fresh
                   if r["provider"] == "hotmail" and r.get("id")]
    try:
        gmail_mark_read(gmail_ids)
    except SystemExit as e:
        print(f"  ! gmail mark-read failed: {e}", file=sys.stderr)
    hotmail_mark_read(hotmail_ids)

    save_state(state)
    print(f"mail-finance-digest: pushed {len(fresh)} items "
          f"({len(gmail_ids)} gmail, {len(hotmail_ids)} hotmail)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
