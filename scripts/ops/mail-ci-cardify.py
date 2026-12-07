#!/usr/bin/env python3
"""mail-ci-cardify — GitHub CI-failure mail -> kanban card comms.

Card mail-notification-distillation (OPS-2019), item 2. Daily sweep of
both mailboxes for GitHub "run failed" notifications from the last
WINDOW_HOURS; each one is distilled into a comment on the card that
the failing commit belongs to, then the mail leaves the inbox (gmail:
INBOX label off; hotmail: move to Archive/Notifications). The mail
becomes redundant — the card comms are the durable record; the hourly
TG watch digest remains the timely alert.

Subject shapes handled:
  [tonezzz/chaba] Run failed: SSOT CI - master (cb0214e)
  [tonezzz/chaba] PR run failed: Ansible Lint - disk-dig.yml: ... (3cef6ad)
  [tonezzz/chaba] Run failed: ... master (abc1234deadbeef)

sha -> card: `git log -1 --format=%s <sha>` in CHABA_REPO, first
[A-Z]{2,5}-NNN[a-z]? token wins (commit subjects carry card refs like
"(OPS-2013a)"). Unmapped shas are counted and skipped — the mail still
gets archived so it can't re-alert forever.

State: ~/.local/state/mail-ci-cardify.json {"done": {"<prov>:<id>": ts}}
Off switch: touch ~/.config/mail-ci-cardify.off

Env: CHABA_REPO, GMAIL_PY, HOTMAIL_GRAPH_PY, MAIL_CI_CARDIFY_WINDOW_H (48),
     MAIL_CI_CARDIFY_STATE, MAIL_CI_CARDIFY_OFF_FILE,
     BOARD_API (default http://127.0.0.1:8787 — job runs on idc03).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
WINDOW_H = float(os.environ.get("MAIL_CI_CARDIFY_WINDOW_H", "48"))
STATE = Path(os.environ.get(
    "MAIL_CI_CARDIFY_STATE",
    HOME / ".local/state/mail-ci-cardify.json"))
OFF_FILE = Path(os.environ.get(
    "MAIL_CI_CARDIFY_OFF_FILE",
    HOME / ".config/mail-ci-cardify.off"))
BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787")
MAX_STATE = 500
SUBPROCESS_TIMEOUT = 120

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)

CI_SENDER_RE = re.compile(r"github\.com$", re.I)
CI_SUBJECT_RE = re.compile(r"run failed|run failure|❌", re.I)
SHA_RE = re.compile(r"\(([0-9a-f]{7,40})\)\s*$", re.I)
CARD_RE = re.compile(r"\b[A-Z]{2,5}-\d{3,5}[a-z]?\b")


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


def card_for_sha(sha):
    """Card ref near <sha>, or None. GitHub mails carry the PR/head sha
    which is often a merge commit ("Merge commit ... into HEAD") or a
    deleted-branch sha — walk back through ~15 subjects so the feature
    commits carrying card refs win."""
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO), "log", "-n", "15",
             "--format=%s", sha],
            capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return None
        for subj in r.stdout.splitlines():
            m = CARD_RE.search(subj)
            if m:
                return m.group(0)
        return None
    except Exception:
        return None


def card_ref_map():
    """{OPS-XXXX ref: card slug id} from card files — /comment wants
    the slug, git subjects carry the ref."""
    out = {}
    cards_dir = REPO / "docs/ssot/kanban/cards"
    try:
        files = list(cards_dir.rglob("*.yml"))
    except Exception:
        return out
    for yml in files:
        try:
            head = yml.read_text()[:3000]
        except Exception:
            continue
        mid = re.search(r"^id:\s*(\S+)", head, re.M)
        mref = re.search(r"^ref:\s*(\S+)", head, re.M)
        if mid and mref:
            out[mref.group(1)] = mid.group(1)
    return out


def board_comment(card_id, text):
    # board-api restricts `from` to known actors — the script name goes
    # in the text instead
    body = json.dumps({"id": card_id, "from": "devin",
                       "text": f"[mail-ci-cardify] {text}"}).encode()
    req = urllib.request.Request(
        BOARD_API + "/comment", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as e:
        print(f"  ! board comment failed for {card_id}: {e}",
              file=sys.stderr)
        return False


def parse_ci(subject):
    """-> (sha, workflow-ish) or None."""
    m = SHA_RE.search(subject or "")
    if not m:
        return None
    return m.group(1).lower()


def gmail_ci_msgs():
    """CI-failure candidates from gmail inbox, last WINDOW_H hours."""
    q = f"in:inbox newer_than:{int(WINDOW_H)}h from:github.com"
    out = []
    tok = None
    while True:
        params = {"q": q, "maxResults": 100}
        if tok:
            params["pageToken"] = tok
        resp = gmail.api("GET", "messages", params)
        for st in resp.get("messages", []):
            mid = st["id"]
            try:
                meta = gmail.api("GET", f"messages/{mid}", {
                    "format": "metadata",
                    "metadataHeaders": ["From", "Subject", "Date"]})
            except SystemExit:
                continue
            hdrs = {h["name"].lower(): h["value"]
                    for h in meta.get("payload", {}).get("headers", [])}
            subj = hdrs.get("subject") or ""
            if not CI_SUBJECT_RE.search(subj):
                continue
            sha = parse_ci(subj)
            out.append({"provider": "gmail", "id": mid,
                        "subject": subj,
                        "date": hdrs.get("date", ""), "sha": sha})
        tok = resp.get("nextPageToken")
        if not tok:
            break
        time.sleep(0.3)
    return out


def hotmail_ci_msgs():
    """CI-failure candidates from hotmail inbox, last WINDOW_H hours."""
    import subprocess as sp
    r = sp.run(
        [sys.executable, str(GRAPH_PY), "mail-list",
         "--folder", "inbox", "-n", "500", "--json"],
        capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
    if r.returncode != 0:
        raise RuntimeError(f"hotmail-graph rc={r.returncode}: "
                           f"{(r.stderr or r.stdout).strip()[-200:]}")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=WINDOW_H)
    out = []
    for m in json.loads(r.stdout):
        frm = (((m.get("from") or {}).get("emailAddress") or {})
               .get("address") or "")
        subj = m.get("subject") or ""
        if not CI_SENDER_RE.search(frm) or not CI_SUBJECT_RE.search(subj):
            continue
        try:
            dt = datetime.fromisoformat(
                (m.get("receivedDateTime") or "")
                .replace("Z", "+00:00"))
        except Exception:
            continue
        if dt < cutoff:
            continue
        out.append({"provider": "hotmail", "id": m.get("id"),
                    "subject": subj,
                    "date": m.get("receivedDateTime", ""),
                    "sha": parse_ci(subj)})
    return out


def archive_gmail(ids):
    for i in range(0, len(ids), 500):
        gmail.api("POST", "messages/batchModify", body={
            "ids": ids[i:i + 500], "removeLabelIds": ["INBOX"]})
        time.sleep(0.4)


_HOTMAIL_DEST = None


def hotmail_dest_folder():
    """Archive/Notifications folder id, falling back to well-known
    'archive'. Resolved once per run."""
    global _HOTMAIL_DEST
    if _HOTMAIL_DEST:
        return _HOTMAIL_DEST
    try:
        r = subprocess.run(
            [sys.executable, str(GRAPH_PY), "mail-folder-list", "--json"],
            capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT)
        folders = json.loads(r.stdout) if r.returncode == 0 else []
        arch = next((f for f in folders
                     if f.get("displayName", "").lower() == "archive"),
                    None)
        if arch:
            kid = next((f for f in folders
                        if f.get("displayName") == "Notifications"
                        and f.get("parentFolderId") == arch.get("id")),
                       None)
            _HOTMAIL_DEST = (kid or arch).get("id") or "archive"
            return _HOTMAIL_DEST
    except Exception as e:
        print(f"  ! folder resolve failed: {e}", file=sys.stderr)
    _HOTMAIL_DEST = "archive"
    return _HOTMAIL_DEST


def archive_hotmail(ids):
    dest = hotmail_dest_folder()
    for i in range(0, len(ids), 20):
        r = subprocess.run(
            [sys.executable, str(GRAPH_PY), "mail-move",
             *ids[i:i + 20], "--folder", dest, "--json"],
            capture_output=True, text=True,
            timeout=SUBPROCESS_TIMEOUT)
        if r.returncode != 0:
            print(f"  ! hotmail archive move failed: "
                  f"{(r.stderr or r.stdout).strip()[-200:]}",
                  file=sys.stderr)


def main():
    if OFF_FILE.exists():
        return 0
    state = load_state()
    done = state.setdefault("done", {})

    commented = skipped_unmapped = archived = 0
    gmail_arch, hotmail_arch = [], []
    ref_map = card_ref_map()

    for prov, fetcher, archiver in (
            ("gmail", gmail_ci_msgs, gmail_arch),
            ("hotmail", hotmail_ci_msgs, hotmail_arch)):
        try:
            msgs = fetcher()
        except Exception as e:
            print(f"mail-ci-cardify: {prov} fetch failed: {e}",
                  file=sys.stderr)
            continue
        for m in msgs:
            key = f"{prov}:{m['id']}"
            if key in done:
                continue
            done[key] = time.time()
            ref = card_for_sha(m["sha"]) if m.get("sha") else None
            # commit subjects sometimes carry a letter suffix the card
            # ref lacks (ADA-1802a -> ADA-1802)
            card = None
            if ref:
                card = (ref_map.get(ref)
                        or ref_map.get(re.sub(r"[a-z]$", "", ref)))
            text = (f"CI failure mail ({prov}): {m['subject']} "
                    f"[{m.get('date', '')[:16]}]"
                    + (f" — maps to {ref}" if ref else ""))
            if card:
                if board_comment(card, text):
                    commented += 1
                else:
                    done.pop(key, None)  # retry next run
                    continue
            else:
                skipped_unmapped += 1
            if m.get("id"):
                archiver.append(m["id"])
                archived += 1

    if gmail_arch:
        try:
            archive_gmail(gmail_arch)
        except SystemExit as e:
            print(f"  ! gmail archive failed: {e}", file=sys.stderr)
    if hotmail_arch:
        archive_hotmail(hotmail_arch)

    save_state(state)
    print(f"mail-ci-cardify: {commented} card comments, "
          f"{skipped_unmapped} unmapped shas, {archived} mails archived")
    return 0


if __name__ == "__main__":
    sys.exit(main())
