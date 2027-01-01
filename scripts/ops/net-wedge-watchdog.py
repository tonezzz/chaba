#!/usr/bin/env python3
"""net-wedge-watchdog.py — detect + auto-heal the physical-LAN wedge.

Incident class 2026-12-02 (card net-wedge-watchdog-auto-restart-networkm-35a510,
ref OPS-1636): mn01's physical network wedged — LAN+WAN+DNS all dead, ARP
chaos across enp1s0+wlx8811 on the same /24, likely suspend/resume — while
tailscale0 kept working. chaba-repo-sync failed hourly until a manual
`ansible mn01 -m service -a "name=NetworkManager state=restarted" --become`.

This job runs CONTROLLER-SIDE (never on the wedged host). Per monitored
host it:

  1. probes LAN health over tailscale ssh — gateway ping, DNS resolve,
     TCP to internet (the same probe style as ssot.host-software.yml);
  2. confirms the wedge signature — ALL physical probes fail while the
     tailscale ssh probe itself succeeds. ssh reaching the host over its
     100.x MagicDNS name proves the tailnet path is alive, which is what
     distinguishes a host wedge from a host that is simply off/asleep;
  3. remediates via ansible ad-hoc service restart (reuses the vaulted
     ansible_become_password — zero new secrets, zero host changes);
  4. re-probes to verify recovery, then reports to the board-api card
     `net-wedge-watchdog` (created on first event, reopened if done).

Guards:
  - RATE LIMIT: at most NET_WEDGE_MAX_RESTARTS (default 2) NM restarts per
    host per day. Beyond that the script comments on the card instead of
    bouncing NM — a host that wedges daily needs hardware/driver
    investigation, not endless restarts.
  - SITE-OUTAGE SUPPRESSION: before remediating, the same LAN probe runs
    locally on the controller. The controller is expected to share the
    monitored site's LAN (tony-dell watches mn01). If the controller's
    own LAN is dead too, the wedge is probably a site/power/ISP event —
    no restarts, one deduped alert. Disable with NET_WEDGE_LOCAL_CHECK=0
    if the watchdog ever moves off-LAN.
  - UNREACHABLE != WEDGE: ssh failure (host off, asleep, tailnet down)
    skips the host entirely — there is no remediation path anyway.

Monitored hosts: Linux NetworkManager hosts only, named by their ssh /
ansible-inventory alias. Default "mn01" (the suspend-prone laptop); extend
via NET_WEDGE_HOSTS="mn01,tony-omen" or --hosts. Non-NM hosts must not be
added — the remediation hardcodes the NetworkManager unit.

State: ~/.local/state/net-wedge-watchdog/state.json (NET_WEDGE_STATE).
Board: BOARD_API env or https://idc03.taila0626a.ts.net:10000.

Usage:
  net-wedge-watchdog.py [--hosts mn01,foo] [--dry-run] [--probe-only]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get(
    "NET_WEDGE_STATE",
    os.path.expanduser("~/.local/state/net-wedge-watchdog/state.json")))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "net-wedge-watchdog"
MAX_RESTARTS = int(os.environ.get("NET_WEDGE_MAX_RESTARTS", "2"))
LOCAL_CHECK = os.environ.get("NET_WEDGE_LOCAL_CHECK", "1") != "0"
ICT = timezone(timedelta(hours=7))

SSH_BASE = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "StrictHostKeyChecking=accept-new"]
PROBE_TIMEOUT = 30
ANSIBLE_TIMEOUT = 180
VERIFY_TIMEOUT_S = 60
VERIFY_POLL_S = 6

# POSIX-sh probe run remotely over ssh (and locally on the controller).
# Emits gw:/dns:/tcp: lines; gw:none means no default route at all.
PROBE_SH = r"""
gw=$(ip route show default 2>/dev/null | awk '{print $3; exit}')
if [ -z "$gw" ]; then echo "gw:none"; else
  ping -c1 -W2 "$gw" >/dev/null 2>&1 && echo "gw:ok" || echo "gw:fail"
fi
getent hosts example.com >/dev/null 2>&1 && echo "dns:ok" || echo "dns:fail"
if command -v curl >/dev/null 2>&1; then
  curl -fsS --max-time 5 -o /dev/null https://1.1.1.1/ 2>/dev/null \
    && echo "tcp:ok" || echo "tcp:fail"
elif command -v python3 >/dev/null 2>&1; then
  python3 -c 'import socket,sys
try:
 s=socket.create_connection(("1.1.1.1",443),5); s.close(); print("tcp:ok")
except Exception: print("tcp:fail")' 2>/dev/null || echo "tcp:fail"
else
  echo "tcp:fail"
fi
"""


def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


def today() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- probes
def parse_probe(out: str) -> dict:
    res = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.strip().split(":", 1)
            if k in ("gw", "dns", "tcp"):
                res[k] = v
    return res


def is_wedged(res: dict) -> bool:
    """Physical-LAN wedge: every physical probe dead (gw fail/none +
    dns fail + tcp fail). Partial failures are degraded, not wedged."""
    return (res.get("gw") in ("fail", "none")
            and res.get("dns") == "fail"
            and res.get("tcp") == "fail")


def is_degraded(res: dict) -> bool:
    return not is_wedged(res) and any(
        res.get(k) in ("fail", "none") for k in ("gw", "dns", "tcp"))


def probe_local() -> dict:
    try:
        r = subprocess.run(["bash", "-c", PROBE_SH], capture_output=True,
                           text=True, timeout=PROBE_TIMEOUT)
        return parse_probe(r.stdout)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def probe_ssh(host: str) -> tuple[str, dict]:
    """Returns (status, probes): status in ok|unreachable|error."""
    try:
        r = subprocess.run(
            SSH_BASE + [host, "sh", "-s"], input=PROBE_SH,
            capture_output=True, text=True, timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "unreachable", {}
    except Exception as e:
        return "error", {"error": f"{type(e).__name__}: {e}"}
    if r.returncode == 255 or not r.stdout.strip():
        return "unreachable", {}
    res = parse_probe(r.stdout)
    if len(res) < 3:
        return "error", {"error": (r.stderr or r.stdout).strip()[:160]}
    return "ok", res


# ------------------------------------------------------------- remediation
def _bounded(cmd: list, secs: int) -> tuple[list, int]:
    """Wrap cmd in `timeout -k` so expiry kills the whole process group.

    subprocess.run(timeout=...) only signals the direct child — for
    ansible-run.sh that is the bash wrapper, so ansible and its children
    survive as orphans (zombie playbook processes, card
    zombie-ansible-playbook-processes-on-ton-2ce972). timeout(1) puts the
    command in its own process group and signals the group, reaching
    grandchildren. Returns (argv, subprocess-timeout-backstop); the
    backstop only fires if timeout(1) itself wedges. Without a timeout
    binary (non-Linux) fall back to the unwrapped command + plain
    timeout.
    """
    t = shutil.which("timeout")
    if not t:
        return list(cmd), secs
    return [t, "-k", "30", str(secs), *cmd], secs + 90


def ansible_restart(host: str) -> tuple[bool, str]:
    """ansible ad-hoc NetworkManager restart via the repo's canonical
    entrypoint (pins ANSIBLE_CONFIG, vault password file, run ledger)."""
    script = REPO / "scripts" / "ansible-run.sh"
    cmd = [str(script), "ad", host, "-m", "service",
           "-a", "name=NetworkManager state=restarted", "--become"]
    cargv, stimeout = _bounded(cmd, ANSIBLE_TIMEOUT)
    try:
        r = subprocess.run(cargv, capture_output=True, text=True,
                           timeout=stimeout)
    except subprocess.TimeoutExpired:
        return False, "ansible-run.sh timed out"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    if r.returncode == 124:
        return False, "ansible-run.sh timed out"
    out = (r.stdout + r.stderr).strip()
    # ad-hoc recap prints e.g. "mn01 | CHANGED => {...}" / "SUCCESS =>";
    # rc==0 is the reliable signal — keep the tail for the card comment.
    tail = " / ".join(out.splitlines()[-2:])[:300]
    return r.returncode == 0, tail


def verify_recovery(host: str, wait_s: int = VERIFY_TIMEOUT_S) -> dict:
    deadline = time.time() + wait_s
    last = {}
    while time.time() < deadline:
        st, res = probe_ssh(host)
        last = res
        if st == "ok" and not is_wedged(res) and not is_degraded(res):
            return {"recovered": True, "probes": res}
        time.sleep(VERIFY_POLL_S)
    return {"recovered": False, "probes": last}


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
        sys.stderr.write(f"net-wedge-watchdog: state write failed: {e}\n")


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "net-wedge-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "net-wedge-watchdog/1.0"})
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
        sys.stderr.write(f"net-wedge-watchdog: comment failed: {msg}\n")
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
            "title": "net-wedge watchdog — LAN-dead/tailscale-alive auto-heal log",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "network", "self-heal", "watchdog"],
            "brief": ("Auto card from scripts/ops/net-wedge-watchdog.py "
                      "(card net-wedge-watchdog-auto-restart-networkm-35a510, "
                      "incident 2026-12-02 mn01). Each comment is one wedge "
                      "event: probes, whether NM was restarted, recovery "
                      "result. Restarts are rate-limited to 2/host/day — "
                      "a host that keeps wedging needs hardware/driver "
                      "investigation, not more NM bounces."),
            "note": "Generated by net-wedge-watchdog — do not dispatch.",
            "help": ("Runbook: docs/ssot/jobs/infrastructure/"
                     "2026-12-05-net-wedge-watchdog.yml. Manual repro: "
                     "scripts/ansible-run.sh ad <host> -m service -a "
                     "'name=NetworkManager state=restarted' --become"),
            "text": "auto-card from net-wedge-watchdog",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"net-wedge-watchdog: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment("[net-wedge-watchdog] wedge event reappeared — card "
                    "reopened.")
            return True
        sys.stderr.write(f"net-wedge-watchdog: reopen failed: {msg}\n")
        return False
    return exists == "open"


# ------------------------------------------------------------------ main
def host_entry(st: dict, host: str) -> dict:
    return st.setdefault("hosts", {}).setdefault(host, {})


def restart_count_today(entry: dict) -> int:
    return int((entry.get("restarts") or {}).get(today(), 0))


def bump_restart(entry: dict) -> None:
    rs = entry.setdefault("restarts", {})
    rs[today()] = int(rs.get(today(), 0)) + 1
    # prune old dates
    entry["restarts"] = {d: n for d, n in rs.items()
                         if d >= (datetime.now(ICT)
                                  - timedelta(days=14)).strftime("%Y-%m-%d")}


def probe_str(res: dict) -> str:
    return " ".join(f"{k}={res.get(k, '?')}" for k in ("gw", "dns", "tcp"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hosts",
                    default=os.environ.get("NET_WEDGE_HOSTS", "mn01"),
                    help="comma-separated ssh/ansible aliases "
                         "(default mn01; Linux+NetworkManager hosts only)")
    ap.add_argument("--dry-run", action="store_true",
                    help="probe and report only — no ansible, no board writes")
    ap.add_argument("--probe-only", action="store_true",
                    help="alias for --dry-run")
    a = ap.parse_args()
    dry = a.dry_run or a.probe_only
    hosts = [h.strip() for h in a.hosts.split(",") if h.strip()]
    if not hosts:
        print("net-wedge-watchdog: empty host list", file=sys.stderr)
        return 2

    state = load_state()
    wedged = []
    reachable = []  # hosts whose tailscale ssh probe answered

    # --- controller self-check: is OUR LAN alive? (site-outage guard)
    site_suspect = False
    if LOCAL_CHECK:
        local = probe_local()
        if is_wedged(local):
            site_suspect = True
            sys.stderr.write(
                f"net-wedge-watchdog: controller LAN wedged "
                f"({probe_str(local)}) — treating as site outage, "
                f"no remediations\n")

    for host in hosts:
        st, res = probe_ssh(host)
        entry = host_entry(state, host)
        entry["last_probe_at"] = now_iso()
        if st != "ok":
            entry["last_status"] = st
            print(f"{host}: unreachable ({st}) — skipped")
            continue
        entry["last_probes"] = res
        reachable.append(host)
        if is_wedged(res):
            wedged.append(host)
            print(f"{host}: WEDGED ({probe_str(res)}) — tailscale ssh alive")
        elif is_degraded(res):
            print(f"{host}: degraded ({probe_str(res)}) — no action")
        else:
            entry["last_status"] = "healthy"
            entry.pop("wedge_since", None)
            print(f"{host}: healthy ({probe_str(res)})")

    # fleet-wide wedge: every reachable monitor dead at once => site event
    fleet_wide = len(hosts) > 1 and bool(wedged) and len(wedged) == len(reachable)

    for host in wedged:
        entry = host_entry(state, host)
        used = restart_count_today(entry)
        suppress_reason = None
        if site_suspect:
            suppress_reason = "controller LAN also dead — site outage?"
        elif fleet_wide:
            suppress_reason = "all monitored hosts wedged at once — site event?"
        if suppress_reason:
            key = f"site_alert_{today()}"
            if not state.get(key):
                if not dry:
                    state[key] = True
                    if ensure_card():
                        comment(f"[{now_iso()}] SUPPRESSED wedge response on "
                                f"{host} ({probe_str(entry.get('last_probes', {}))})"
                                f" — {suppress_reason}. No NM restart. "
                                f"Investigate site power/ISP/router.")
                print(f"{host}: wedge SUPPRESSED — {suppress_reason}")
            else:
                print(f"{host}: wedge suppressed ({suppress_reason})")
            continue

        if used >= MAX_RESTARTS:
            key = f"rate_alert_{host}_{today()}"
            if not state.get(key):
                if not dry:
                    state[key] = True
                    if ensure_card():
                        comment(f"[{now_iso()}] RATE LIMIT on {host}: "
                                f"{used} NM restarts today (cap "
                                f"{MAX_RESTARTS}), still wedged "
                                f"({probe_str(entry.get('last_probes', {}))}). "
                                f"Stop bouncing — needs hardware/driver "
                                f"investigation (suspend/resume, dual-NIC "
                                f"same-/24 ARP chaos).")
                print(f"{host}: rate-limited ({used}/{MAX_RESTARTS} today)")
            continue

        if dry:
            print(f"{host}: DRY-RUN would restart NetworkManager "
                  f"({used}/{MAX_RESTARTS} restarts today)")
            continue

        if not ensure_card():
            sys.stderr.write("net-wedge-watchdog: card unavailable — "
                             "aborting remediation\n")
            continue
        bump_restart(entry)
        ok, detail = ansible_restart(host)
        comment(f"[{now_iso()}] {host} LAN wedge detected "
                f"({probe_str(entry.get('last_probes', {}))}); "
                f"restart #{restart_count_today(entry)}/day via ansible "
                f"service NetworkManager — {'OK' if ok else 'FAILED'} "
                f"({detail}).")
        if not ok:
            entry["last_status"] = "remediate-failed"
            print(f"{host}: ansible restart FAILED: {detail}")
            continue

        rec = verify_recovery(host)
        entry["last_recovery"] = rec
        if rec["recovered"]:
            entry["last_status"] = "recovered"
            comment(f"[{now_iso()}] {host} recovered after NM restart "
                    f"({probe_str(rec['probes'])}).")
            print(f"{host}: recovered ({probe_str(rec['probes'])})")
        else:
            entry["last_status"] = "still-wedged"
            comment(f"[{now_iso()}] {host} STILL wedged {VERIFY_TIMEOUT_S}s "
                    f"after NM restart ({probe_str(rec['probes'])}) — "
                    f"NM bounce insufficient; investigate driver/firmware.")
            print(f"{host}: still wedged after restart")

    if not dry:
        save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
