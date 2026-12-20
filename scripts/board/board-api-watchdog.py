#!/usr/bin/env python3
"""board-api-watchdog.py — probe board-api /health, alert on wedge/degrade.

Card board-api-wedge-watchdog-v2 (re-file of AUD-2763 / archived
board-api-wedge-watchdog). board-api.service on idc03 is THE mutation
door (cards/lessons/reports/inbox/publish per AGENTS.md
unified-mutation-door) and until now had no external liveness probe —
mddb-cms has cms-wedge-watchdog, litellm has liveliness-watchdog,
board-api had only its in-process accept-loop watchdog (which covers a
dead accept queue, not a alive-but-degraded service).

Runs ON idc03 via the ssot.jobs.yml timer (job board-api-watchdog,
5min cadence). Each run:

  1. GETs the board-api /health endpoint (BOARD_API_HEALTH_URL /
     --url override; default http://127.0.0.1:8787/health — the service
     binds localhost; the :10000 tailnet URL is the edge front, probing
     localhost isolates the service itself). BOARD_API_PROBE_TIMEOUT_S.
  2. A run is UNHEALTHY when the probe fails (non-200/timeout) OR the
     payload shows degradation even on HTTP 200 (card spec item 4 —
     the degraded-but-alive case):
       - commit_outbox_pending > 0 (durable gave-up card writes still
         awaiting the sweep — the mutation surface is quietly losing
         writes)
       - pub_outbox_due > 0 (publication deliveries past their backoff
         — sinks are wedged)
       - wp_write_fail_streak >= BOARD_API_WP_FAIL_ALERT (default 3 —
         sustained WP upstream failures; a single transient is noise)
     Missing fields (older board-api build) are treated as healthy.
  3. Tracks consecutive unhealthy runs in
     ~/.local/state/board-api-watchdog-probe/state.json.
  4. After BOARD_API_ALERT_AFTER (default 3, ~15min at the 5min
     cadence) posts ONE deduped alert: ensure/reopen the board-api card
     `board-api-wedge-alert` and comment the probe detail. Does NOT
     restart board-api.service — auto-remediation stays gated behind a
     card decision (the in-process liveness watchdog already owns
     accept-loop auto-restart).
  5. Hard-down nuance: if board-api itself is unreachable the alert
     comment can't post — the run still appends a record to the
     in-process watchdog spool (~/.local/state/board-api-watchdog/
     alerts.jsonl) which board-api drains to a card comms/inbox entry
     on its next start, and on the first healthy run after an
     undelivered episode the watchdog posts a WAS-DOWN note so the
     incident is never silent.
  6. Recovery posts one RESOLVED comment and closes the episode —
     including the alert card itself (close_pending retries the
     /action close on later healthy runs if the board flaps).

Board door for comments: BOARD_API env or the local service
(http://127.0.0.1:8787) — falls back to the tailnet edge URL.
Usage: board-api-watchdog.py [--url URL] [--dry-run] [--check]
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

STATE = Path(os.environ.get(
    "BOARD_API_WATCHDOG_STATE",
    os.path.expanduser("~/.local/state/board-api-watchdog-probe/state.json")))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "http://127.0.0.1:8787").rstrip("/")
BOARD_API_EDGE = "https://idc03.taila0626a.ts.net:10000"
CARD_ID = "board-api-wedge-alert"
URL = os.environ.get("BOARD_API_HEALTH_URL",
                     "http://127.0.0.1:8787/health")
PROBE_TIMEOUT_S = int(os.environ.get("BOARD_API_PROBE_TIMEOUT_S", "10"))
ALERT_AFTER = int(os.environ.get("BOARD_API_ALERT_AFTER", "3"))
WP_FAIL_ALERT = int(os.environ.get("BOARD_API_WP_FAIL_ALERT", "3"))
# Same spool the in-process accept-loop watchdog drains on startup —
# a hard-down board-api cannot be commented on, so the record waits
# for post-restart delivery instead of being lost.
SPOOL = Path(os.environ.get(
    "BOARD_API_WATCHDOG_SPOOL",
    os.path.expanduser("~/.local/state/board-api-watchdog/alerts.jsonl")))
ICT = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


# ------------------------------------------------------------------ probe
def probe(url: str, timeout_s: int) -> dict:
    """Returns {ok, status, detail, degraded, payload}. ok = HTTP 200
    within timeout; degraded = HTTP 200 but the payload reports a
    wedged outbox or sustained WP write failures."""
    try:
        r = subprocess.run(
            ["curl", "-sS", "--max-time", str(timeout_s), url],
            capture_output=True, text=True, timeout=timeout_s + 5)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": 0, "detail": "curl timeout",
                "degraded": False, "payload": None}
    except Exception as e:
        return {"ok": False, "status": 0, "degraded": False,
                "payload": None,
                "detail": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return {"ok": False, "status": 0, "degraded": False,
                "payload": None,
                "detail": f"curl rc={r.returncode} "
                          f"{err[-1] if err else ''}"[:200]}
    try:
        payload = json.loads(r.stdout or "")
    except ValueError:
        return {"ok": False, "status": 0, "degraded": False,
                "payload": None, "detail": "non-JSON health body"}
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        return {"ok": False, "status": 200, "degraded": False,
                "payload": payload, "detail": "health ok!=true"}
    reasons = degradation_reasons(payload)
    return {"ok": True, "status": 200, "degraded": bool(reasons),
            "payload": payload,
            "detail": "; ".join(reasons)[:300]}


def degradation_reasons(p: dict) -> list:
    """Degraded-but-alive signals from the /health payload. Fields
    absent on older board-api builds read as healthy."""
    reasons = []
    commit_pending = p.get("commit_outbox_pending")
    if isinstance(commit_pending, int) and commit_pending > 0:
        reasons.append(f"commit_outbox_pending={commit_pending}")
    pub_due = p.get("pub_outbox_due")
    if isinstance(pub_due, int) and pub_due > 0:
        reasons.append(f"pub_outbox_due={pub_due}")
    streak = p.get("wp_write_fail_streak")
    if isinstance(streak, int) and streak >= WP_FAIL_ALERT:
        reasons.append(f"wp_write_fail_streak={streak}")
    return reasons


def spool_alert(reason: str) -> None:
    """Durable record for the post-restart drain — survives a board-api
    that is down too long for the comment path."""
    try:
        SPOOL.parent.mkdir(parents=True, exist_ok=True)
        rec = {"at": now_iso(), "epoch": time.time(), "pid": os.getpid(),
               "reason": f"board-api-watchdog: {reason}"[:300]}
        with open(SPOOL, "a") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception as e:
        sys.stderr.write(f"board-api-watchdog: spool write failed: {e}\n")


# ----------------------------------------------------------------- state
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
    except Exception as e:
        sys.stderr.write(f"board-api-watchdog: state write failed: {e}\n")


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30,
        base: str | None = None):
    url = f"{base or BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "board-api-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "board-api-watchdog/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def post(path: str, body: dict) -> tuple[bool, str]:
    for base in (BOARD_API, BOARD_API_EDGE):
        st, payload, err = api(path, body, base=base)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        last = f"http {st}: {err or payload}"
    return False, last


def comment(text: str) -> bool:
    ok, msg = post("/comment", {"id": CARD_ID, "from": "chaba",
                                "text": text[:900]})
    if not ok:
        sys.stderr.write(f"board-api-watchdog: comment failed: {msg}\n")
    return ok


def card_state() -> str:
    payload = None
    for base in (BOARD_API, BOARD_API_EDGE):
        st, payload, _ = api(f"/card/{CARD_ID}", base=base)
        if st == 404:
            return "missing"
        if st == 200 and isinstance(payload, dict) and "card" in payload:
            col = (payload.get("card") or {}).get("column") or "backlog"
            return "done" if col == "done" else "open"
    return "error"


def close_card() -> bool:
    """Close the alert card at episode end — the RESOLVED/WAS-DOWN
    comment is the record; column:done keeps review for real work
    (card review-heap-tranche-2-machine-alert-producers: the watchdog
    used to comment 'episode closed' but leave the card in review
    forever). True when the card is already done/missing or the close
    landed; False on board errors so close_pending retries next run."""
    exists = card_state()
    if exists in ("done", "missing"):
        return True
    if exists != "open":
        return False
    ok, msg = post("/action", {"id": CARD_ID, "do": "close",
                               "from": "chaba"})
    if not ok:
        sys.stderr.write(f"board-api-watchdog: card close failed: "
                         f"{msg}\n")
    return ok


def ensure_card() -> bool:
    """Create or reopen the auto card. Returns True when known-open."""
    exists = card_state()
    if exists == "missing":
        body = {
            "id": CARD_ID,
            "title": "board-api wedge watchdog — health/degrade alert log",
            "column": "review",
            "review_kind": "triage",
            "priority": "high",
            "tags": ["ops", "board-api", "idc03", "watchdog"],
            "brief": ("Auto card from scripts/board/board-api-watchdog.py "
                      "(card board-api-wedge-watchdog-v2). Each comment is "
                      "one unhealthy episode: consecutive /health probe "
                      "failures or degraded-but-alive signals "
                      "(commit/pub outbox backlog, WP write-failure "
                      "streak). The watchdog does NOT restart "
                      "board-api.service — auto-remediation is gated "
                      "behind a card decision."),
            "note": "Generated by board-api-watchdog — do not dispatch.",
            "help": ("Manual check: curl -m10 http://127.0.0.1:8787/health "
                     "on idc03 (or https://idc03.taila0626a.ts.net:10000/"
                     "health via edge). Remediate: ssh idc03 'systemctl "
                     "--user status chaba-board-api.service'."),
            "text": "auto-card from board-api-watchdog",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"board-api-watchdog: card create failed: "
                         f"{msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment("[board-api-watchdog] unhealthy signal reappeared — "
                    "card reopened.")
            return True
        sys.stderr.write(f"board-api-watchdog: reopen failed: {msg}\n")
        return False
    return exists == "open"


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=URL)
    ap.add_argument("--dry-run", action="store_true",
                    help="probe and print only — no state, no board writes")
    ap.add_argument("--check", action="store_true",
                    help="print state and exit")
    a = ap.parse_args()

    state = load_state()
    fails = int(state.get("consecutive_failures") or 0)

    if a.check:
        print(json.dumps({"url": a.url, "consecutive_failures": fails,
                          "alerted": bool(state.get("alerted"))}, indent=1))
        return 0

    res = probe(a.url, PROBE_TIMEOUT_S)
    unhealthy = (not res["ok"]) or res["degraded"]
    print(f"{now_iso()} {a.url} -> "
          f"{'ok' if res['ok'] else 'FAIL'} http={res['status']} "
          f"{'DEGRADED ' if res['degraded'] else ''}{res['detail']}")

    if a.dry_run:
        return 0 if not unhealthy else 1

    if not unhealthy:
        if state.get("alerted"):
            if ensure_card():
                comment(f"[{now_iso()}] RESOLVED — board-api healthy "
                        f"again after {fails} consecutive unhealthy "
                        f"probe(s). Episode closed; no restart was "
                        f"performed (auto-remediation gated).")
            state["alerted"] = False
            state["close_pending"] = True
        elif fails >= ALERT_AFTER:
            # the episode never reached the alert threshold delivery —
            # board-api was likely down too long to comment on. Leave
            # one note so the outage is never silent, plus the spool
            # record the post-restart drain delivers.
            if ensure_card():
                comment(f"[{now_iso()}] WAS DOWN — board-api failed "
                        f"{fails} consecutive health probes and "
                        f"recovered before/without an alert landing "
                        f"(~{fails * 5}min window). Check journal for "
                        f"the gap; the in-process watchdog spool also "
                        f"recorded it.")
                state["close_pending"] = True
            spool_alert(f"recovered after {fails} failed probes "
                        f"(alert never delivered)")
        # drain a pending episode close — retried every healthy run
        # until the card lands in done (board-api flap can't strand it)
        if state.get("close_pending") and close_card():
            state["close_pending"] = False
        state["consecutive_failures"] = 0
        state["last_ok_at"] = now_iso()
        state["last_status"] = "ok"
    else:
        fails += 1
        state["consecutive_failures"] = fails
        state["last_status"] = "degraded" if res["ok"] else "fail"
        state["last_detail"] = res["detail"][:200]
        state["last_fail_at"] = now_iso()
        if fails >= ALERT_AFTER and not state.get("alerted"):
            spool_alert(f"unhealthy {fails} consecutive probes: "
                        f"{res['detail'][:200]}")
            if not ensure_card():
                sys.stderr.write("board-api-watchdog: alert card "
                                 "unavailable — will retry next run\n")
            else:
                kind = ("DEGRADED (HTTP 200 but)" if res["ok"]
                        else "WEDGE SUSPECTED —")
                comment(f"[{now_iso()}] {kind} board-api unhealthy for "
                        f"{fails} consecutive probes (~{fails * 5}min): "
                        f"{res['detail'] or 'probe failed'}. "
                        f"Probe: {a.url}. Payload: "
                        f"{json.dumps(res['payload'])[:400] if res['payload'] else 'n/a'}. "
                        f"Verify: ssh idc03 'systemctl --user status "
                        f"chaba-board-api.service; curl -m10 {a.url}'. "
                        f"Auto-restart NOT enabled — in-process "
                        f"accept-loop watchdog owns that; this covers "
                        f"alive-but-degraded.")
                state["alerted"] = True
        elif fails >= ALERT_AFTER and state.get("alerted"):
            # stay quiet inside an open episode; surface milestone counts
            if fails in (6, 12, 24):
                if ensure_card():
                    comment(f"[{now_iso()}] still unhealthy — {fails} "
                            f"consecutive probes "
                            f"({res['detail'][:120]}).")

    save_state(state)
    return 0 if not unhealthy else 1


if __name__ == "__main__":
    sys.exit(main())
