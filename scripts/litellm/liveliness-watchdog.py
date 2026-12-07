#!/usr/bin/env python3
"""liveliness-watchdog.py — probe LiteLLM /health/liveliness, alert on wedge.

Incident class 2026-12-05 (card litellm-liveliness-watchdog, ref OPS-1809;
parent OPS-1808 litellm-gateway-wedged-idc03-20261205): litellm.service on
idc03 accepted TCP on :4000 but served zero requests for ~65min — the wedge
was silent until embed-lane-news timed out. A 5-min probe catches this class
in minutes instead of hours.

Runs ON idc03 (the gateway host) via the ssot.jobs.yml timer. Each run:

  1. GETs http://100.102.134.91:4000/health/liveliness with a 10s timeout
     (LITELLM_LIVELINESS_URL / --url override; LITELLM_PROBE_TIMEOUT_S).
  2. Tracks consecutive failures in
     ~/.local/state/litellm-liveliness-watchdog/state.json.
  3. After LITELLM_ALERT_AFTER (default 2) consecutive failures posts ONE
     deduped alert: ensure/reopen the board-api card `litellm-liveliness-alert`
     and comment the probe detail. A recovery comment is posted when the
     probe returns 200 after an alerted episode.

Deliberately does NOT restart litellm.service — auto-remediation is gated
behind a card decision (see the watchdog card comms). The consecutive-
failure counter is kept in state so a future remediation layer can key off
it (e.g. restart via ansible unit-lifecycle after N failures/day).

Board: BOARD_API env or https://idc03.taila0626a.ts.net:10000.
Usage: liveliness-watchdog.py [--url URL] [--dry-run] [--check]
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

STATE = Path(os.environ.get(
    "LITELLM_WATCHDOG_STATE",
    os.path.expanduser("~/.local/state/litellm-liveliness-watchdog/state.json")))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "litellm-liveliness-alert"
URL = os.environ.get(
    "LITELLM_LIVELINESS_URL",
    "http://100.102.134.91:4000/health/liveliness")
PROBE_TIMEOUT_S = int(os.environ.get("LITELLM_PROBE_TIMEOUT_S", "10"))
ALERT_AFTER = int(os.environ.get("LITELLM_ALERT_AFTER", "2"))
ICT = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


# ------------------------------------------------------------------ probe
def probe(url: str, timeout_s: int) -> dict:
    """Returns {ok, status, detail}. ok = HTTP 200 within timeout."""
    try:
        r = subprocess.run(
            ["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
             "--max-time", str(timeout_s), url],
            capture_output=True, text=True, timeout=timeout_s + 5)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": 0, "detail": "curl timeout"}
    except Exception as e:
        return {"ok": False, "status": 0,
                "detail": f"{type(e).__name__}: {e}"}
    code = (r.stdout or "").strip()
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return {"ok": False, "status": 0,
                "detail": f"curl rc={r.returncode} {err[-1] if err else ''}"[:200]}
    try:
        status = int(code)
    except ValueError:
        return {"ok": False, "status": 0, "detail": f"bad http_code {code!r}"}
    return {"ok": status == 200, "status": status,
            "detail": "" if status == 200 else f"http {status}"}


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
        sys.stderr.write(f"liveliness-watchdog: state write failed: {e}\n")


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "litellm-liveliness-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "litellm-liveliness-watchdog/1.0"})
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
    st, payload, err = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {err or payload}"


def comment(text: str) -> bool:
    ok, msg = post("/comment", {"id": CARD_ID, "from": "chaba",
                                "text": text[:900]})
    if not ok:
        sys.stderr.write(f"liveliness-watchdog: comment failed: {msg}\n")
    return ok


def card_state() -> str:
    st, payload, _ = api(f"/card/{CARD_ID}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def ensure_card() -> bool:
    """Create or reopen the auto card. Returns True when known-open."""
    exists = card_state()
    if exists == "missing":
        body = {
            "id": CARD_ID,
            "title": "litellm liveliness watchdog — wedge alert log",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "litellm", "idc03", "self-heal", "watchdog"],
            "brief": ("Auto card from scripts/litellm/liveliness-watchdog.py "
                      "(card litellm-liveliness-watchdog, incident OPS-1808 "
                      "2026-12-05: :4000 accepted TCP but served zero "
                      "requests for ~65min). Each comment is one wedge "
                      "episode: consecutive probe failures, recovery "
                      "result. The watchdog does NOT restart litellm — "
                      "auto-remediation is gated behind a card decision."),
            "note": "Generated by liveliness-watchdog — do not dispatch.",
            "help": ("Manual check: curl -m10 "
                     "http://100.102.134.91:4000/health/liveliness. "
                     "Remediate: ssh idc03 systemctl --user restart "
                     "litellm.service (or ansible unit-lifecycle)."),
            "text": "auto-card from litellm-liveliness-watchdog",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"liveliness-watchdog: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment("[litellm-liveliness-watchdog] wedge reappeared — card "
                    "reopened.")
            return True
        sys.stderr.write(f"liveliness-watchdog: reopen failed: {msg}\n")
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
    print(f"{now_iso()} {a.url} -> "
          f"{'ok' if res['ok'] else 'FAIL'} http={res['status']} "
          f"{res['detail']}")

    if a.dry_run:
        return 0 if res["ok"] else 1

    if res["ok"]:
        if state.get("alerted"):
            if ensure_card():
                comment(f"[{now_iso()}] RECOVERED — /health/liveliness "
                        f"back to 200 after {fails} consecutive failure(s). "
                        f"Wedge episode closed; no restart was performed "
                        f"(auto-remediation gated).")
            state["alerted"] = False
        state["consecutive_failures"] = 0
        state["last_ok_at"] = now_iso()
        state["last_status"] = "ok"
    else:
        fails += 1
        state["consecutive_failures"] = fails
        state["last_status"] = "fail"
        state["last_error"] = res["detail"][:200]
        state["last_fail_at"] = now_iso()
        if fails >= ALERT_AFTER and not state.get("alerted"):
            if not ensure_card():
                sys.stderr.write("liveliness-watchdog: alert card "
                                 "unavailable — will retry next run\n")
            else:
                comment(f"[{now_iso()}] WEDGE SUSPECTED — "
                        f"/health/liveliness failing {fails} consecutive "
                        f"probes ({res['detail'] or 'non-200/timeout'}, "
                        f"~{fails * 5}min). LiteLLM may be accepting TCP "
                        f"but serving nothing (OPS-1808 signature). "
                        f"Verify: ssh idc03 'systemctl --user status "
                        f"litellm.service; curl -m10 {a.url}'. "
                        f"Auto-restart NOT enabled — pending card "
                        f"decision; consecutive_failures counter is "
                        f"tracked for it.")
                state["alerted"] = True
        elif fails >= ALERT_AFTER and state.get("alerted"):
            # stay quiet inside an open episode; surface milestone counts
            if fails in (6, 12, 24):
                if ensure_card():
                    comment(f"[{now_iso()}] still wedged — {fails} "
                            f"consecutive liveliness failures "
                            f"({res['detail'][:120]}).")

    save_state(state)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
