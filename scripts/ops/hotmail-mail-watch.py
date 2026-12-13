#!/usr/bin/env python3
"""hotmail-mail-watch — TG digest for flagged unread Hotmail/Graph mail.

Polls unread inbox messages via scripts/hotmail-graph.py (Graph OAuth2,
~/.config/secrets/hotmail-graph.env), classifies them into buckets, and
pushes ONE board_notify digest per PUSH_INTERVAL_S window — flagged mail
is reported once (seen-id state) and then marked read via
mail-mark-read, so the unread list stays meaningful instead of growing
forever. A failed push leaves ids unseen+unread and retries next tick.

Flagged buckets (v1 rules, extend FLAG_RULES as needed):
  ci-failures  sender *@github.com + subject ~ fail|error|❌
  security     sender microsoft.* / subject ~ security|sign-in|verify|code|alert
Everything else unread is counted but never pushed or marked.

State: ~/.local/state/hotmail-mail-watch.json  {"seen": [...], "last_push": ts, "last_run": ts}
Off switch: touch ~/.config/hotmail-mail-watch.off  (each tick exits silently)

Env overrides: HOTMAIL_MAIL_WATCH_STATE, HOTMAIL_MAIL_WATCH_OFF_FILE,
HOTMAIL_MAIL_WATCH_INTERVAL_S (digest min spacing, default 3600),
HOTMAIL_MAIL_WATCH_FETCH_N (unread fetch cap, default 200),
HOTMAIL_GRAPH_PY (script path), CHABA_REPO (repo root for hotmail-graph.py).
Board notify env (BOARD_NOTIFY_CHANNEL=tg, BOARD_NOTIFY_TG_CHAT_ID, ...)
comes from the systemd unit — see ssot.jobs.yml hotmail-mail-watch.

Card: hotmail-mailbox-consumer (ADA-1802).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
STATE = Path(os.environ.get(
    "HOTMAIL_MAIL_WATCH_STATE",
    HOME / ".local/state/hotmail-mail-watch.json"))
OFF_FILE = Path(os.environ.get(
    "HOTMAIL_MAIL_WATCH_OFF_FILE",
    HOME / ".config/hotmail-mail-watch.off"))
FETCH_N = int(os.environ.get("HOTMAIL_MAIL_WATCH_FETCH_N", "200"))
PUSH_INTERVAL_S = int(os.environ.get("HOTMAIL_MAIL_WATCH_INTERVAL_S", "3600"))
MAX_SEEN = 500
MAX_LINES_PER_BUCKET = 5
SUBPROCESS_TIMEOUT = 90

sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "board"))
import board_notify  # noqa: E402

# Ephemeral senders — OTP/login codes; moved to the well-known Archive
# folder on sight, never digested (card mail-notification-distillation).
EPHEMERAL_SENDERS = [
    "notify.cloudflare.com",
]

# (bucket label, sender regex, subject regex, re flags) — first match wins.
# Deliberately narrow: plain GitHub PR/issue noise is counted but never
# pushed — only CI failures and account-security mail alert.
FLAG_RULES = [
    ("CI failures", r"github\.com$", r"fail|error|❌", re.I),
    ("Security", r"microsoft\.com$|accountprotection", r"security|sign-in|verify|code|alert", re.I),
]


def _rule_hit(rule, sender, subject):
    label, s_re, subj_re, flags = rule
    if not re.search(s_re, sender, flags):
        return None
    if not re.search(subj_re, subject, flags):
        return None
    return label


def sender_domain(sender):
    return sender.rsplit("@", 1)[-1]


def is_ephemeral(sender):
    domain = sender_domain(sender)
    return any(domain == d or domain.endswith("." + d)
               for d in EPHEMERAL_SENDERS)


def classify(msg):
    """-> bucket label or None (unflagged)."""
    frm = ((msg.get("from") or {}).get("emailAddress") or {})
    sender = frm.get("address", "")
    subject = msg.get("subject") or ""
    for rule in FLAG_RULES:
        label = _rule_hit(rule, sender, subject)
        if label:
            return label
    return None


def fetch_unread():
    """Raw message dicts from hotmail-graph.py --json. Raises on failure."""
    r = subprocess.run(
        [sys.executable, str(GRAPH_PY), "mail-list", "--unread",
         "-n", str(FETCH_N), "--json"],
        capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
    if r.returncode != 0:
        raise RuntimeError(
            f"hotmail-graph.py rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[-300:]}")
    return json.loads(r.stdout)


def archive_ephemeral(ids):
    """Move OTP/code mail to the well-known Archive folder. Best-effort."""
    if not ids:
        return 0
    moved = 0
    for i in range(0, len(ids), 20):
        chunk = ids[i:i + 20]
        try:
            r = subprocess.run(
                [sys.executable, str(GRAPH_PY), "mail-move",
                 *chunk, "--folder", "archive", "--json"],
                capture_output=True, text=True,
                timeout=SUBPROCESS_TIMEOUT)
            if r.returncode == 0:
                try:
                    moved += len(json.loads(r.stdout).get("moved", []))
                except Exception:
                    moved += len(chunk)
            else:
                print(f"hotmail-mail-watch: ephemeral move failed: "
                      f"{(r.stderr or r.stdout).strip()[-200:]}",
                      file=sys.stderr)
        except Exception as e:
            print(f"hotmail-mail-watch: ephemeral move error: {e}",
                  file=sys.stderr)
    return moved


def mark_read(ids):
    """PATCH isRead=true on delivered flagged messages. Best-effort."""
    if not ids:
        return True
    try:
        r = subprocess.run(
            [sys.executable, str(GRAPH_PY), "mail-mark-read", *ids],
            capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
        if r.returncode != 0:
            print(f"hotmail-mail-watch: mark-read failed: "
                  f"{(r.stderr or r.stdout).strip()[-200:]}", file=sys.stderr)
            return False
        return True
    except Exception as e:
        print(f"hotmail-mail-watch: mark-read error: {e}", file=sys.stderr)
        return False


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"seen": [], "last_run": None}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE)


def digest_title(flagged, n_ephemeral=0):
    buckets = {}
    for label, _ in flagged:
        buckets[label] = buckets.get(label, 0) + 1
    summary = ", ".join(f"{n} {b}" for b, n in sorted(buckets.items()))
    eph = f", {n_ephemeral} ephemeral archived" if n_ephemeral else ""
    return f"Hotmail: {len(flagged)} flagged unread ({summary}{eph})"


def digest_body(new_flagged, total_unread, n_ephemeral=0):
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
            sender = (((m.get("from") or {}).get("emailAddress") or {})
                      .get("address", "?"))
            subj = (m.get("subject") or "(no subject)")[:90]
            lines.append(f"  • {subj} — {sender}")
        if len(msgs) > MAX_LINES_PER_BUCKET:
            lines.append(f"  … +{len(msgs) - MAX_LINES_PER_BUCKET} more")
    return "\n".join(lines)


def main():
    if OFF_FILE.exists():
        return 0
    if not GRAPH_PY.is_file():
        print(f"hotmail-mail-watch: {GRAPH_PY} missing", file=sys.stderr)
        return 1
    try:
        msgs = fetch_unread()
    except Exception as e:
        print(f"hotmail-mail-watch: fetch failed: {e}", file=sys.stderr)
        return 1

    state = load_state()
    seen = set(state.get("seen") or [])
    last_push = float(state.get("last_push") or 0)

    flagged, flagged_new, ephemeral_ids = [], [], []
    for m in msgs:
        frm = ((m.get("from") or {}).get("emailAddress") or {})
        sender = frm.get("address", "")
        if m.get("id") and is_ephemeral(sender):
            ephemeral_ids.append(m["id"])
            continue
        label = classify(m)
        if not label:
            continue
        flagged.append((label, m))
        if m.get("id") not in seen:
            flagged_new.append((label, m))

    n_ephemeral = archive_ephemeral(ephemeral_ids)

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
                seen |= {m.get("id") for _, m in flagged_new if m.get("id")}
            else:
                print("hotmail-mail-watch: push failed — ids stay "
                      "unseen/unread, retry next tick", file=sys.stderr)
        else:
            wait = int(PUSH_INTERVAL_S - (now - last_push))
            print(f"hotmail-mail-watch: deferred {len(flagged_new)} new "
                  f"flagged, next digest in ~{wait}s")

    # Every flagged message already delivered (in seen) gets marked read —
    # reported-once mail leaves the unread list. Undelivered flagged_new
    # (push failed or deferred) stays unread for the next tick.
    to_mark = [m.get("id") for _, m in flagged
               if m.get("id") in seen]
    if to_mark:
        mark_read(to_mark)

    state["seen"] = sorted(seen)[-MAX_SEEN:]
    state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_state(state)

    print(f"hotmail-mail-watch: {'pushed' if pushed else 'no-push'} "
          f"({len(flagged_new)} new flagged of {len(flagged)} flagged, "
          f"{n_ephemeral} ephemeral archived, {len(msgs)} unread, "
          f"{len(to_mark)} marked read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
