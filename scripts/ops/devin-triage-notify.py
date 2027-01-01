#!/usr/bin/env python3
"""devin-triage-notify.py — turn devin-desktop-triage verdicts into
focus-inbox signals (detect -> notify bridge).

Runs on the ansible CONTROLLER (localhost post_task of
devin-desktop-triage.yml), reading the same TRIAGE_PAYLOAD /
TRIAGE_ACTIONS env the report writer uses. Per-host streak state lives in
~/.local/state/devin-triage/state.json so a scheduled run on tony-dell and
a manual run from a laptop keep independent streaks — the scheduled
controller's state is canonical.

Notify policy (alert-fatigue gate):
  - non-HEALTHY streak 1            -> record only, silent
  - same signature streak >= 2      -> one inbox entry per episode
  - signature CHANGES while already non-HEALTHY -> notify immediately
    (escalating/changed condition is new information)
  - recovery to HEALTHY after a notified episode -> one "resolved" entry
  - HEALTHY with no prior notification -> silent

Inbox contract is identical to memory-access-probe --emit-inbox
(MEM-3888) / bench-kanban-triage --emit-inbox (OPS-3866):
POST {board_api}/inbox {label, text, priority, tags, session, owner}.

Board-api discovery: $BOARD_API, else probe http://127.0.0.1:8787 then
https://idc03.taila0626a.ts.net:10000 (first answering /health wins).
Never raises — a bridge or state failure must not fail the playbook.
"""

import json
import os
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE_PATH = Path(os.environ.get(
    "DEVIN_TRIAGE_STATE",
    Path.home() / ".local/state/devin-triage/state.json"))

HIGH_PRIORITY = {"EDQUOT", "APP_DEAD_WATCHDOG_DEAD", "WATCHDOG_DEGRADED"}
MEDIUM_PRIORITY = {"MEM_PRESSURE", "TMP_PRESSURE",
                   "TMPFS_WORKTREE_PRESSURE", "APP_DEAD"}

BOARD_CANDIDATES = [
    "http://127.0.0.1:8787",
    "https://idc03.taila0626a.ts.net:10000",
]


def _post_inbox(base: str, label: str, text: str, priority: str) -> bool:
    body = json.dumps({
        "label": label,
        "text": text,
        "priority": priority,
        "tags": ["devin", "devin-triage", "host-stress"],
        "session": "devin-desktop-triage",
        "owner": "tony",
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/inbox", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True
    except Exception as e:
        print(f"inbox POST failed ({label}): {e}")
        return False


def _board_api() -> str | None:
    env = os.environ.get("BOARD_API")
    candidates = [env] if env else []
    candidates += BOARD_CANDIDATES
    for base in candidates:
        try:
            with urllib.request.urlopen(base.rstrip("/") + "/health",
                                        timeout=5) as r:
                if r.status == 200:
                    return base.rstrip("/")
        except Exception:
            continue
    return None


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {"hosts": {}}


def _save_state(state: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(STATE_PATH.parent),
                                   prefix=".state-", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp, STATE_PATH)
    except Exception as e:
        print(f"state save failed: {e}")


def _priority(sig: str) -> str:
    if sig in HIGH_PRIORITY:
        return "high"
    if sig in MEDIUM_PRIORITY:
        return "medium"
    return "low"


def _verdict_line(v: dict, action: str, streak: int) -> str:
    f = v.get("facts") or {}
    wt = v.get("worktrees") or []
    reapable = [w.get("path") for w in wt if w.get("reapable")]
    parts = [
        f"devin-triage {v.get('host')}: {v.get('signature')}"
        f"/{v.get('subline')} streak={streak} action={action}",
        f"detail: {v.get('detail')}",
        f"procs={f.get('procs')} tmp={f.get('tmp_pct')}% "
        f"mem={f.get('mem_avail_mb')}MiB swap={f.get('swap_used_pct')}% "
        f"code132_24h={f.get('code132_24h')}",
    ]
    if reapable:
        parts.append("reapable: " + ", ".join(reapable[:5]))
    if v.get("recommendation"):
        parts.append(f"recommendation: {v['recommendation']}")
    return " | ".join(parts)


def main() -> int:
    try:
        rows = json.loads(os.environ.get("TRIAGE_PAYLOAD", "[]"))
        actions = json.loads(os.environ.get("TRIAGE_ACTIONS", "{}"))
    except Exception as e:
        print(f"notify: bad payload env: {e}")
        return 0
    if not rows:
        return 0

    state = _load_state()
    hosts = state.setdefault("hosts", {})
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pending = []  # (label, text, priority)

    for v in rows:
        host = v.get("host") or "unknown"
        sig = v.get("signature") or "UNKNOWN"
        action = actions.get(host, "?")
        prev = hosts.get(host) or {}
        prev_sig = prev.get("sig")
        notified_sig = prev.get("notified_sig")

        if sig == "HEALTHY":
            if notified_sig:
                pending.append((
                    f"devin-triage-{host}",
                    f"devin-triage {host}: RESOLVED — was {notified_sig}, "
                    f"now HEALTHY (action={action}). "
                    f"recommendation: {v.get('recommendation', 'n/a')}",
                    "low"))
            hosts[host] = {"sig": sig, "streak": 0, "notified_sig": None,
                           "last_run": now}
            continue

        streak = (prev.get("streak") or 0) + 1 if sig == prev_sig else 1
        changed_while_bad = bool(prev_sig) and prev_sig != "HEALTHY" \
            and sig != prev_sig
        should_notify = (streak >= 2 and notified_sig != sig) \
            or changed_while_bad

        hosts[host] = {
            "sig": sig,
            "streak": streak,
            "notified_sig": sig if should_notify else notified_sig,
            "notified_at": now if should_notify else prev.get("notified_at"),
            "last_run": now,
        }
        if should_notify:
            pending.append((f"devin-triage-{host}",
                            _verdict_line(v, action, streak),
                            _priority(sig)))

    _save_state(state)

    if not pending:
        print(f"notify: {len(rows)} verdict(s), all quiet "
              f"(streak-gated)")
        return 0

    base = _board_api()
    if not base:
        print("notify: board-api unreachable — signals dropped "
              f"({len(pending)} pending)")
        return 0
    sent = sum(1 for label, text, pri in pending
               if _post_inbox(base, label, text, pri))
    print(f"notify: {sent}/{len(pending)} inbox signal(s) via {base}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never fail the play
        print(f"notify: unexpected error (non-fatal): {e}")
        sys.exit(0)
