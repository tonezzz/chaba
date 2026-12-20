#!/usr/bin/env python3
"""wedge-watchdog.py — probe openchamber :3000 /health, alert + gated auto-restart.

Incident class 2026-12-15 (card openchamber-ada-ocb-wedged-silently-add-e659b5,
ref ADA-2606): openchamber.service on idc02 stayed systemd-active and listening
on 127.0.0.1:3000, but HTTP hung indefinitely — the ~10-day-old managed
OpenCode child wedged (Transport timeouts, openchamber's own [lifecycle]
periodic health check logged 'failed class=timeout'). The unit's
Restart=always never fired because the main process never exited — a
wedged-but-alive server is invisible to systemd. Manual
`systemctl --user restart` recovered it.

Runs ON idc02 via the ssot.jobs.yml timer (job openchamber-wedge-watchdog).
Each run:

  1. GETs http://127.0.0.1:3000/health with a short curl timeout
     (OPENCHAMBER_HEALTH_URL / --url override; OPENCHAMBER_PROBE_TIMEOUT_S).
  2. Tracks consecutive failures in
     ~/.local/state/openchamber-wedge-watchdog/state.json.
  3. After OPENCHAMBER_ALERT_AFTER (default 2, ~4min at the 2min cadence)
     posts ONE deduped alert: ensure/reopen the board-api card
     `openchamber-wedge-alert` and comment the probe detail.
  4. After OPENCHAMBER_RESTART_AFTER (default 3, ~6min) restarts
     openchamber.service — gated: skipped while openchamber-update.service
     is active/activating/reloading (the monthly updater restarts
     openchamber itself; a probe restart mid-update is pure noise), while
     the target unit itself is activating/reloading, inside the restart
     cooldown (OPENCHAMBER_RESTART_COOLDOWN_S, default 20min), or past the
     daily budget (OPENCHAMBER_MAX_RESTARTS_PER_DAY, default 6).
  5. Post-restart it polls /health for OPENCHAMBER_POST_RESTART_WAIT_S
     (default 60s — the node web process serves /health as soon as it
     binds; the managed opencode child re-spawns behind it) and comments
     the outcome; a later ok probe posts RECOVERED, closes the episode,
     and moves the alert card to done (close_pending retries the close
     on later ok runs if the board flaps).

Modeled on scripts/mddb/cms-wedge-watchdog.py (same probe -> deduped
board-api card -> gated auto-restart -> post-restart poll contract).
Auto-restart is enabled per this card's spec — bounded by cooldown +
daily cap + the update/activating guards. A wedge overlapping the
monthly openchamber-update window alerts immediately but defers restart
until the update unit exits.

Board: BOARD_API env or https://idc03.taila0626a.ts.net:10000.
Usage: wedge-watchdog.py [--url URL] [--dry-run] [--check]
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

# `systemctl --user` needs the user bus; over ssh/manual runs the env may
# be absent even though lingering keeps /run/user/<uid> alive.
if "XDG_RUNTIME_DIR" not in os.environ:
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"

STATE = Path(os.environ.get(
    "OPENCHAMBER_WATCHDOG_STATE",
    os.path.expanduser("~/.local/state/openchamber-wedge-watchdog/state.json")))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "openchamber-wedge-alert"
URL = os.environ.get(
    "OPENCHAMBER_HEALTH_URL", "http://127.0.0.1:3000/health")
UNIT = os.environ.get("OPENCHAMBER_WATCHDOG_UNIT", "openchamber.service")
UPDATE_UNIT = os.environ.get(
    "OPENCHAMBER_UPDATE_UNIT", "openchamber-update.service")
PROBE_TIMEOUT_S = int(os.environ.get("OPENCHAMBER_PROBE_TIMEOUT_S", "8"))
ALERT_AFTER = int(os.environ.get("OPENCHAMBER_ALERT_AFTER", "2"))
RESTART_AFTER = int(os.environ.get("OPENCHAMBER_RESTART_AFTER", "3"))
RESTART_COOLDOWN_S = int(os.environ.get("OPENCHAMBER_RESTART_COOLDOWN_S", "1200"))
MAX_RESTARTS_PER_DAY = int(os.environ.get("OPENCHAMBER_MAX_RESTARTS_PER_DAY", "6"))
POST_RESTART_WAIT_S = int(os.environ.get("OPENCHAMBER_POST_RESTART_WAIT_S", "60"))
RESTART_SUBPROC_TIMEOUT_S = int(
    os.environ.get("OPENCHAMBER_RESTART_SUBPROC_TIMEOUT_S", "150"))
ICT = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


def now_epoch() -> float:
    return datetime.now(tz=timezone.utc).timestamp()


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


def wait_health(url: str, timeout_s: int, interval_s: int = 3) -> bool:
    """Poll /health until 200 or timeout. Used post-restart."""
    deadline = now_epoch() + timeout_s
    while now_epoch() < deadline:
        if probe(url, min(PROBE_TIMEOUT_S, 10))["ok"]:
            return True
        time.sleep(interval_s)
    return False


# ------------------------------------------------------------ systemd bits
def unit_state(unit: str) -> str:
    """systemctl --user is-active -> state text ('' on error)."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=15)
        return (r.stdout or "").strip() or (r.stderr or "").strip()
    except Exception:
        return ""


def update_active() -> bool:
    """Defer restart while the monthly updater owns the unit — it restarts
    openchamber.service itself and a probe restart mid-update is noise.
    is-active exits non-zero on 'activating' (the whole run for a
    oneshot) — match the state text."""
    return unit_state(UPDATE_UNIT) in ("active", "activating", "reloading")


def restart_unit() -> tuple[bool, str]:
    """systemctl --user restart <UNIT>; bounded by subproc timeout."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "restart", UNIT],
            capture_output=True, text=True,
            timeout=RESTART_SUBPROC_TIMEOUT_S)
        if r.returncode == 0:
            return True, "restart ok"
        err = (r.stderr or r.stdout or "").strip().splitlines()
        return False, f"rc={r.returncode} {err[-1] if err else ''}"[:200]
    except subprocess.TimeoutExpired:
        # systemctl can block until the unit's own TimeoutStartUSec; a
        # timeout here usually still means the restart job is running.
        return True, (f"restart issued (systemctl still waiting after "
                      f"{RESTART_SUBPROC_TIMEOUT_S}s)")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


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
        sys.stderr.write(f"openchamber-wedge-watchdog: state write failed: {e}\n")


def today() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d")


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "openchamber-wedge-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "openchamber-wedge-watchdog/1.0"})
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
        sys.stderr.write(f"openchamber-wedge-watchdog: comment failed: {msg}\n")
    return ok


def card_state() -> str:
    st, payload, _ = api(f"/card/{CARD_ID}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def close_card() -> bool:
    """Close the alert card at episode end — the RECOVERED comment is
    the record; column:done keeps review for real work (card
    review-heap-tranche-2-machine-alert-producers: the watchdog used
    to comment 'episode closed' but leave the card in review forever).
    True when the card is already done/missing or the close landed;
    False on board errors so close_pending retries next run."""
    exists = card_state()
    if exists in ("done", "missing"):
        return True
    if exists != "open":
        return False
    ok, msg = post("/action", {"id": CARD_ID, "do": "close",
                               "from": "chaba"})
    if not ok:
        sys.stderr.write("openchamber-wedge-watchdog: card close "
                         f"failed: {msg}\n")
    return ok


def ensure_card() -> bool:
    """Create or reopen the auto card. Returns True when known-open."""
    exists = card_state()
    if exists == "missing":
        body = {
            "id": CARD_ID,
            "title": "openchamber wedge watchdog — :3000 health alert log",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "openchamber", "ada-ocb", "idc02",
                     "self-heal", "watchdog"],
            "brief": ("Auto card from scripts/openchamber/wedge-watchdog.py "
                      "(card openchamber-ada-ocb-wedged-silently-add-e659b5, "
                      "ref ADA-2606: 2026-12-15 openchamber.service on idc02 "
                      "stayed active(running) and listening on "
                      "127.0.0.1:3000 while HTTP hung indefinitely — the "
                      "managed OpenCode child wedged; manual restart "
                      "recovered). Each comment is one wedge episode: "
                      "probe failures, auto-restart attempts (update-unit "
                      "guard + cooldown + daily cap), recovery result."),
            "note": "Generated by openchamber-wedge-watchdog — do not dispatch.",
            "help": ("Manual check: curl -m8 http://127.0.0.1:3000/health "
                     "on idc02. Remediate: ssh idc02 'systemctl --user "
                     "restart openchamber.service' (node web process "
                     "rebinds :3000 in seconds; managed opencode child "
                     "re-spawns behind it)."),
            "text": "auto-card from openchamber-wedge-watchdog",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"openchamber-wedge-watchdog: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment("[openchamber-wedge-watchdog] wedge reappeared — card reopened.")
            return True
        sys.stderr.write(f"openchamber-wedge-watchdog: reopen failed: {msg}\n")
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
        print(json.dumps({"url": a.url, "unit": UNIT,
                          "consecutive_failures": fails,
                          "alerted": bool(state.get("alerted")),
                          "episode_restarts": int(
                              state.get("episode_restarts") or 0),
                          "restarts_today": int(
                              state.get("restarts_today") or 0),
                          "last_restart_at": state.get("last_restart_at")},
                         indent=1))
        return 0

    res = probe(a.url, PROBE_TIMEOUT_S)
    print(f"{now_iso()} {a.url} -> "
          f"{'ok' if res['ok'] else 'FAIL'} http={res['status']} "
          f"{res['detail']}")

    if a.dry_run:
        return 0 if res["ok"] else 1

    if res["ok"]:
        episode_restarts = int(state.get("episode_restarts") or 0)
        wedge_ended = bool(state.get("alerted") or episode_restarts)
        if wedge_ended:
            if ensure_card():
                comment(f"[{now_iso()}] RECOVERED — /health back to 200 "
                        f"after {fails} consecutive failure(s)"
                        + (f"; {episode_restarts} auto-restart(s) this "
                           f"episode." if episode_restarts else
                           " (no restart needed)."))
            state["alerted"] = False
            state["episode_restarts"] = 0
        # close the alert card once the episode is over — close_pending
        # retries the /action close on later ok runs if the board flaps
        if wedge_ended:
            state["close_pending"] = True
        if state.get("close_pending") and not state.get("alerted") \
                and close_card():
            state["close_pending"] = False
        state["consecutive_failures"] = 0
        state["last_ok_at"] = now_iso()
        state["last_status"] = "ok"
        state.pop("restart_deferred", None)
    else:
        fails += 1
        state["consecutive_failures"] = fails
        state["last_status"] = "fail"
        state["last_error"] = res["detail"][:200]
        state["last_fail_at"] = now_iso()
        episode_restarts = int(state.get("episode_restarts") or 0)
        restarted_this_run = False

        if fails >= ALERT_AFTER and not state.get("alerted"):
            if not ensure_card():
                sys.stderr.write("openchamber-wedge-watchdog: alert card "
                                 "unavailable — will retry next run\n")
            else:
                comment(f"[{now_iso()}] WEDGE SUSPECTED — "
                        f"{UNIT} /health failing {fails} consecutive "
                        f"probes ({res['detail'] or 'non-200/timeout'}, "
                        f"~{fails * 2}min at 2min cadence). Signature of "
                        f"the 2026-12-15 incident (ADA-2606): process "
                        f"alive but HTTP hung — Restart=always never "
                        f"fires on a wedged-but-running unit. Auto-restart "
                        f"armed at {RESTART_AFTER} consecutive failures "
                        f"(gated: {UPDATE_UNIT} guard, "
                        f"{RESTART_COOLDOWN_S}s cooldown, "
                        f"{MAX_RESTARTS_PER_DAY}/day cap). Verify: ssh "
                        f"idc02 'systemctl --user status {UNIT}; "
                        f"curl -m8 http://127.0.0.1:3000/health'.")
                state["alerted"] = True

        if fails >= RESTART_AFTER:
            # ---- restart gates -------------------------------------
            if update_active():
                state["restart_deferred"] = "update-active"
                print(f"{now_iso()} restart deferred — {UPDATE_UNIT} "
                      f"active/activating", file=sys.stderr)
            else:
                state.pop("restart_deferred", None)
                last_restart = state.get("last_restart_at_epoch") or 0
                in_cooldown = (now_epoch() - float(last_restart)
                               < RESTART_COOLDOWN_S)
                rdate = state.get("restarts_date") or ""
                rcount = (int(state.get("restarts_today") or 0)
                          if rdate == today() else 0)
                ustate = unit_state(UNIT)
                if ustate in ("activating", "reloading"):
                    print(f"{now_iso()} restart skipped — {UNIT} is "
                          f"{ustate} (mid startup)", file=sys.stderr)
                elif in_cooldown:
                    print(f"{now_iso()} restart skipped — cooldown "
                          f"({RESTART_COOLDOWN_S}s)", file=sys.stderr)
                elif rcount >= MAX_RESTARTS_PER_DAY:
                    if not state.get("cap_notified") and ensure_card():
                        comment(f"[{now_iso()}] RESTART BUDGET EXHAUSTED "
                                f"— {rcount} auto-restarts today "
                                f"(cap {MAX_RESTARTS_PER_DAY}). {UNIT} "
                                f"still failing {fails} consecutive "
                                f"probes; manual intervention needed. "
                                f"Verify: ssh idc02 'systemctl --user "
                                f"status {UNIT}; journalctl --user -u "
                                f"{UNIT} -n 100'.")
                        state["cap_notified"] = True
                else:
                    restarted_this_run = True
                    ok, detail = restart_unit()
                    state["last_restart_at"] = now_iso()
                    state["last_restart_at_epoch"] = now_epoch()
                    state["restarts_date"] = today()
                    state["restarts_today"] = rcount + 1
                    state["episode_restarts"] = episode_restarts + 1
                    state["cap_notified"] = False
                    print(f"{now_iso()} restart {UNIT}: {detail}",
                          file=sys.stderr)
                    if ensure_card():
                        comment(f"[{now_iso()}] AUTO-RESTART — {fails} "
                                f"consecutive /health failures "
                                f"({res['detail'][:120]}). Issued "
                                f"'systemctl --user restart {UNIT}' "
                                f"({detail}; restart #{rcount + 1} "
                                f"today, cap {MAX_RESTARTS_PER_DAY}). "
                                f"Polling /health for "
                                f"{POST_RESTART_WAIT_S}s…")
                    healthy = wait_health(a.url, POST_RESTART_WAIT_S)
                    if healthy:
                        if ensure_card():
                            comment(f"[{now_iso()}] POST-RESTART OK — "
                                    f"/health back to 200 within "
                                    f"{POST_RESTART_WAIT_S}s of the "
                                    f"restart. The managed opencode "
                                    f"child re-spawns behind the web "
                                    f"process; episode closes on the "
                                    f"next ok probe.")
                        state["alerted"] = False
                        state["episode_restarts"] = 0
                        state["consecutive_failures"] = 0
                        state["last_ok_at"] = now_iso()
                        state["last_status"] = "ok"
                        state["close_pending"] = True
                    else:
                        if ensure_card():
                            comment(f"[{now_iso()}] POST-RESTART STILL "
                                    f"FAILING — /health not back within "
                                    f"{POST_RESTART_WAIT_S}s. Cooldown "
                                    f"{RESTART_COOLDOWN_S}s + daily cap "
                                    f"{MAX_RESTARTS_PER_DAY} bound further "
                                    f"attempts; check journalctl --user -u "
                                    f"{UNIT} on idc02.")

        # milestone pings inside a long open episode (skipped on runs that
        # just fired a restart — those already commented)
        if fails in (8, 16, 32) and not restarted_this_run:
            if ensure_card():
                comment(f"[{now_iso()}] still failing — {fails} "
                        f"consecutive /health probes "
                        f"({res['detail'][:120]}).")

    save_state(state)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
