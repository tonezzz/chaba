#!/usr/bin/env python3
"""host-absence-watch.py — dual-path host-down detector -> board-api card.

Born 2026-12-19 (card tony-omen-hard-down-2026-12-19-diagnose-866ee0):
tony-omen lost tailnet+LAN simultaneously for ~1h mid-install and NOTHING
paged. Root coverage gap: the whole host-down alerting plane is anchored
on omen itself — timer-timeline-update + timer-sentinel + ssh-canary +
staleness-sentinel + chaba-fleet-status all run ON tony_omen, and
job-health-sweep is per-host self-monitoring (a dead host can't report
its own death). fleet-status's host-vitals probe only runs inside the
daily 07:35 chaba-fleet-status job — up to ~24h detection latency, and it
renders a snapshot, it does not page.

This watcher runs on a DIFFERENT host (declared on tony_dell in
ssot.jobs.yml) and probes each watched host over BOTH paths:

  tailnet — ssh via the host's tailnet address/alias
  lan     — ssh via the LAN address (HostKeyAlias keeps host-key checks
            working when the LAN IP has no known_hosts entry of its own)

Alert rule per watch target (state in
~/.local/state/host-absence-watch.json):

  * both paths fail for BOTH_FAIL_TICKS consecutive ticks -> card
    `host-down-<id>` (the incident signature: host absent at L2, not a
    routing/NM wedge — ssh timeouts on both paths)
  * a single path fails for SINGLE_FAIL_TICKS consecutive ticks -> same
    card (tailnet-only loss still kills remote ops; LAN-only loss kills
    local services that bind LAN)
  * recovery (all paths answering) after an alerted episode ->
    '[host-absence-watch] recovered' comment + card closed via /action

Card writes are idempotent: deterministic card id, create-or-comment,
close on green — same contract as job-health-sweep.

Env:
  BOARD_API / RUNNER_API   board-api base (default idc03 tailnet :10000)
  HOST_ABSENCE_WATCH      JSON map overriding WATCH, e.g.
      {"tony-omen": {"label": "tony-omen",
                     "tailnet": "tony-omen",
                     "lan": "tony@192.168.2.86",
                     "lan_host_key_alias": "tony-omen"}}
  HOST_ABSENCE_STATE      state file path override
  HOST_ABSENCE_DRY_RUN=1  probe + decide, print actions, never POST
  HOST_ABSENCE_SSH_OPTS   extra ssh options (testing)

Exit 0 normally; 1 only on internal error (bad config) — probe failures
are the finding, not a crash (same contract class as host-ready-check).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE = Path(os.environ.get(
    "HOST_ABSENCE_STATE",
    str(Path.home() / ".local/state/host-absence-watch.json"))).expanduser()
DRY_RUN = os.environ.get("HOST_ABSENCE_DRY_RUN") == "1"

SSH_CONNECT_TIMEOUT = os.environ.get("HOST_ABSENCE_SSH_TIMEOUT", "6")
BOTH_FAIL_TICKS = int(os.environ.get("HOST_ABSENCE_BOTH_TICKS", "3"))
SINGLE_FAIL_TICKS = int(os.environ.get("HOST_ABSENCE_SINGLE_TICKS", "12"))
PING_EVERY_TICKS = int(os.environ.get("HOST_ABSENCE_PING_EVERY", "12"))

# Default watch set — tony-omen is the host whose 2026-12-19 outage
# exposed the gap. Other hosts can be added here or via
# HOST_ABSENCE_WATCH; keep entries to hosts with NO independent watcher.
WATCH = {
    "tony-omen": {
        "label": "tony-omen",
        "tailnet": "tony-omen",                    # ssh alias -> 100.75.102.88
        "lan": "tony@192.168.2.86",
        "lan_host_key_alias": "tony-omen",
    },
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_watch() -> dict:
    raw = os.environ.get("HOST_ABSENCE_WATCH")
    if raw:
        return json.loads(raw)
    return WATCH


def ssh_probe(target: str, host_key_alias: str = "") -> tuple[bool, str]:
    """(ok, detail). ok = ssh 'true' roundtrip succeeded."""
    cmd = ["ssh", "-o", "BatchMode=yes",
           "-o", f"ConnectTimeout={SSH_CONNECT_TIMEOUT}",
           "-o", "ConnectionAttempts=1"]
    extra = os.environ.get("HOST_ABSENCE_SSH_OPTS")
    if extra:
        cmd += extra.split()
    if host_key_alias:
        cmd += ["-o", f"HostKeyAlias={host_key_alias}",
                "-o", "StrictHostKeyChecking=yes"]
    cmd += [target, "true"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return True, ""
        err = (r.stderr or "").strip().splitlines()
        return False, (err[-1][:120] if err else f"rc={r.returncode}")
    except Exception as e:  # noqa: BLE001 — probe failure IS the signal
        return False, f"{type(e).__name__}: {e}"[:120]


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "host-absence-watch/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "host-absence-watch/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload
    except Exception:
        return 0, {}


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error'."""
    st, payload = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    return "done" if (payload.get("card") or {}).get("column") == "done" else "open"


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {payload}"


def comment(card_id: str, text: str) -> bool:
    ok, msg = post("/comment", {"id": card_id, "from": "chaba",
                                "text": text[:500]})
    if not ok:
        sys.stderr.write(f"host-absence-watch: comment failed: {msg}\n")
    return ok


def ensure_card(wid: str, cfg: dict, paths: dict[str, tuple[bool, str]],
                ent: dict) -> bool:
    """Create-or-reopen the host-down card. Returns True when open."""
    card_id = f"host-down-{wid}"
    exists = card_state(card_id)
    down = [p for p, (ok, _) in paths.items() if not ok]
    detail = "; ".join(
        f"{p}: {'OK' if ok else 'FAIL (' + err + ')'}"
        for p, (ok, err) in paths.items())
    streak = ent.get("episode_ticks", 0)
    mins = streak * TICK_MINUTES
    if exists == "missing":
        body = {
            "id": card_id,
            "title": f"Host unreachable — {cfg.get('label', wid)} "
                     f"({'+'.join(down)} down ~{mins}min)",
            "column": "backlog",
            "priority": "high",
            "tags": ["ops", "host-down", "host-absence-watch", wid],
            "brief": ("Automated dual-path probe (scripts/ops/"
                      "host-absence-watch.py on tony-dell, "
                      "ssot.jobs.yml host-absence-watch) lost ssh "
                      "reachability. Both tailnet and LAN timing out "
                      "together = host absent at L2 (suspend/poweroff/"
                      "panic/hardware), NOT a network-manager wedge — "
                      "the nm01 wedge signature keeps tailscale alive. "
                      "Remote recovery needs WoL (check host_vars "
                      "wake_on_lan) or a physical power-button check; "
                      "this card auto-closes when both paths answer."),
            "note": (f"{wid} unreachable on {', '.join(down)} for "
                     f"~{mins}min ({streak} consecutive ticks). "
                     f"Probes: {detail}. Generated by "
                     "host-absence-watch — do not dispatch."),
            "help": ("On recovery the card closes itself; the closing "
                     "comment carries the outage window. Diagnose on "
                     "return: journalctl -b -1 -e -p err, then check "
                     "suspend/panic/OOM. See docs/ssot/jobs/monitoring/"
                     "2026-12-19-host-absence-watch.yml."),
            "text": "auto-card from host-absence-watch",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"host-absence-watch: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": card_id, "do": "move",
                                   "column": "backlog", "from": "chaba"})
        if ok:
            comment(card_id, f"[host-absence-watch] {wid} unreachable "
                             f"again ({detail}) — card reopened.")
            return True
        sys.stderr.write(f"host-absence-watch: reopen failed: {msg}\n")
        return exists == "open"
    return True


def close_card(wid: str, ent: dict) -> None:
    card_id = f"host-down-{wid}"
    if card_state(card_id) != "open":
        return
    start = ent.get("episode_start") or "?"
    ok, msg = post("/action", {"id": card_id, "do": "close",
                               "column": "done", "from": "chaba"})
    if ok:
        comment(card_id, f"[host-absence-watch] {wid} reachable again "
                         f"on all paths — episode since {start} "
                         f"auto-closed.")
    else:
        sys.stderr.write(f"host-absence-watch: close failed: {msg}\n")


# tick length is only used for human-readable '~Nmin' in card text;
# the systemd timer cadence is declared in ssot.jobs.yml (5min).
TICK_MINUTES = 5


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


def main() -> int:
    watch = load_watch()
    if not isinstance(watch, dict) or not watch:
        sys.stderr.write("host-absence-watch: empty/invalid watch config\n")
        return 1
    state = load_state()
    hosts = state.setdefault("hosts", {})
    board_ok = True

    for wid, cfg in watch.items():
        ent = hosts.setdefault(wid, {"tailnet_fails": 0, "lan_fails": 0,
                                     "both_fails": 0, "episode_ticks": 0,
                                     "alerted": False, "ping_tick": 0})
        paths = {}
        paths["tailnet"] = ssh_probe(str(cfg.get("tailnet") or wid))
        lan_target = str(cfg.get("lan") or "")
        if lan_target:
            paths["lan"] = ssh_probe(
                lan_target, str(cfg.get("lan_host_key_alias") or ""))
        n_ok = sum(1 for ok, _ in paths.values() if ok)
        all_ok = n_ok == len(paths)

        if all_ok:
            ent["tailnet_fails"] = ent["lan_fails"] = ent["both_fails"] = 0
            episode_start = ent.pop("episode_start", None)
            if episode_start and ent.get("alerted"):
                ent["alerted"] = False
                ent["episode_ticks"] = 0
                ent["episode_start"] = episode_start  # for close_card text
                if DRY_RUN:
                    print(f"[dry] would close host-down-{wid}")
                else:
                    close_card(wid, ent)
                ent.pop("episode_start", None)
            continue

        # streak accounting
        for pname, (ok, _err) in paths.items():
            key = f"{pname}_fails"
            ent[key] = 0 if ok else int(ent.get(key) or 0) + 1
        ent["both_fails"] = (ent["both_fails"] + 1
                             if n_ok == 0 else 0)
        ent["episode_ticks"] = int(ent.get("episode_ticks") or 0) + 1
        if not ent.get("episode_start"):
            ent["episode_start"] = now_iso()

        should_alert = (ent["both_fails"] >= BOTH_FAIL_TICKS or
                        any(int(ent.get(f"{p}_fails") or 0)
                            >= SINGLE_FAIL_TICKS
                            for p in paths))
        if should_alert and not ent.get("alerted"):
            ent["alerted"] = True
            ent["ping_tick"] = 0
            if DRY_RUN:
                print(f"[dry] would open host-down-{wid} "
                      f"({ent['episode_ticks']} ticks down)")
            else:
                if not ensure_card(wid, cfg, paths, ent):
                    board_ok = False
        elif ent.get("alerted"):
            ent["ping_tick"] = int(ent.get("ping_tick") or 0) + 1
            if ent["ping_tick"] >= PING_EVERY_TICKS:
                ent["ping_tick"] = 0
                detail = "; ".join(
                    f"{p}: {'OK' if ok else 'FAIL'}"
                    for p, (ok, _e) in paths.items())
                if DRY_RUN:
                    print(f"[dry] would ping host-down-{wid} ({detail})")
                else:
                    comment(f"host-down-{wid}",
                            f"[host-absence-watch] {wid} still "
                            f"unreachable ({detail}) — "
                            f"{ent['episode_ticks']} ticks.")
        # partial outage (one path up) below alert threshold: state only.

    if DRY_RUN:
        print(json.dumps({"hosts": hosts}, indent=1, sort_keys=True))
        # Dry-run normally writes nothing; an explicit HOST_ABSENCE_STATE
        # override opts into state persistence so multi-tick alert/
        # recovery transitions can be exercised in tests.
        if os.environ.get("HOST_ABSENCE_STATE"):
            save_state(state)
    else:
        save_state(state)
    return 0 if board_ok else 1


if __name__ == "__main__":
    sys.exit(main())
