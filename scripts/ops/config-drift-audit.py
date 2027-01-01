#!/usr/bin/env python3
"""config-drift-audit — ansible host-config playbook drift sweep -> board card.

Runs the codified host-config playbooks in report mode (no *_apply) and
alerts on drift. Portable hosts (tony-macbook, mn01) sleep/off-net
normally — unreachable is skipped, never alerted.

Audited playbooks emit a canonical verdict line parsed here:
    DRIFT-AUDIT playbook=<file> host=<h> drift=yes|no detail=<...>

Alert semantics mirror job-health-sweep.py: one auto card
`config-drift-audit`, comments only when the drift signature changes,
auto-close when green. State ~/.local/state/config-drift-audit.json.

Exit 0 when the sweep completes (even with drift found — drift is data,
not sweep failure). Exit 1 only when the sweep itself cannot run
(ansible missing, zero audits completed).

Env: BOARD_API/RUNNER_API override the board-api base URL,
     CHABA_REPO overrides the repo root (default ~/CascadeProjects/chaba),
     CONFIG_DRIFT_STATE overrides the state file path.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = Path(os.environ.get(
    "CHABA_REPO", Path.home() / "CascadeProjects/chaba")).expanduser()
ANSIBLE_DIR = REPO / "ansible"
STATE = Path(os.environ.get(
    "CONFIG_DRIFT_STATE",
    Path.home() / ".local/state/config-drift-audit.json")).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "config-drift-audit"
ICT = timezone(timedelta(hours=7))

# (playbook, --limit) — report mode only; the *_apply vars stay false so
# nothing mutates. Order matters only for readable output.
AUDITS = [
    ("playbooks/tony-macbook-net.yml", "tony-macbook"),
    ("playbooks/tony-macbook-base.yml", "tony-macbook"),
    ("playbooks/mn01-base.yml", "mn01"),
    ("playbooks/tony-omen-base.yml", "tony-omen"),
    ("playbooks/tony-omen-services.yml", "tony-omen"),
    ("playbooks/tony-dell-base.yml", "tony-dell"),
    ("playbooks/idc03-base.yml", "idc03"),
    ("playbooks/idc02-base.yml", "idc02"),
    ("playbooks/con01-base.yml", "con01"),
    # SYS-1638: NM wifi profiles + vault PSKs — one entry per wifi host
    # (the audit matches verdict host==limit, so the wifi_clients group
    # can't be a single --limit).
    ("playbooks/wifi-profiles.yml", "tony-macbook"),
    ("playbooks/wifi-profiles.yml", "tony-dell"),
    ("playbooks/wifi-profiles.yml", "tony-omen"),
    ("playbooks/wifi-profiles.yml", "mn01"),
    # OPS-1643: host OS-layer health (failed units, disk, zram, mem) —
    # complements job-health-sweep which owns declared-job timers.
    ("playbooks/fleet-health.yml", "tony-macbook"),
    ("playbooks/fleet-health.yml", "tony-dell"),
    ("playbooks/fleet-health.yml", "tony-omen"),
    ("playbooks/fleet-health.yml", "mn01"),
    ("playbooks/fleet-health.yml", "idc02"),
    ("playbooks/fleet-health.yml", "idc03"),
    ("playbooks/fleet-health.yml", "con01"),
]

# playbook -> the -e var that runs its converge apply. None = read-only
# checks; drift there means investigate the host, nothing to apply.
# OPS-1649: surfaced as copy-paste fix hints in drift alerts.
APPLY_VARS = {
    "tony-macbook-net.yml": "tony_macbook_net_apply",
    "tony-macbook-base.yml": "tony_macbook_base_apply",
    "mn01-base.yml": "mn01_base_apply",
    "tony-omen-base.yml": "tony_omen_base_apply",
    "tony-omen-services.yml": "tony_omen_services_apply",
    "tony-dell-base.yml": "tony_dell_base_apply",
    "idc03-base.yml": "idc03_base_apply",
    "idc02-base.yml": "idc02_base_apply",
    "con01-base.yml": "con01_base_apply",
    "wifi-profiles.yml": "wifi_apply",
    "fleet-health.yml": None,
}


def apply_hint(v: dict) -> str:
    """Copy-paste remediation command for one drifted audit verdict."""
    base = ("cd ~/CascadeProjects/chaba && scripts/ansible-run.sh "
            f"playbooks/{v['playbook']} --limit {v['host']}")
    var = APPLY_VARS.get(v["playbook"])
    if var is None:
        return (f"no converge playbook — investigate {v['host']} "
                f"({base} reproduces the check)")
    return f"{base} -e {var}=true"


DRIFT_RE = re.compile(r"DRIFT-AUDIT\s+playbook=(\S+)\s+host=(\S+)\s+"
                      r"drift=(yes|no)\s+detail=(.*)")
# Ansible's secret scrubber rewrites any vaulted scalar wherever it appears
# in task results — including single chars like '0'/'1'/'3' and hostnames
# used as secret values (e.g. SECRETS_LOCAL_HOST=tony-dell). That mangles
# recap digits (failed=0 -> failed=$REDACTED$), verdict hostnames, and even
# playbook names in the verdict line (idc03-base.yml contains '0' and '3').
# So: failure state comes from the process rc + UNREACHABLE! literal, and
# verdicts are matched on nothing — each audit is a single-playbook,
# single-host --limit run, so any DRIFT-AUDIT line in the output is ours.
UNREACHABLE_RE = re.compile(r"UNREACHABLE!")

# systemd user units have a minimal PATH; resolve once, fall back to the
# controller's standard location.
ANSIBLE_PLAYBOOK = (os.environ.get("ANSIBLE_PLAYBOOK")
                    or shutil.which("ansible-playbook")
                    or "/usr/bin/ansible-playbook")


def _bounded(cmd: list, secs: int) -> tuple[list, int]:
    """Wrap cmd in `timeout -k` so expiry kills the whole process group.

    subprocess.run(timeout=...) only signals the direct child — ansible's
    forked workers survive as orphans stuck writing results to dead pipes
    (zombie ansible-playbook processes, card
    zombie-ansible-playbook-processes-on-ton-2ce972). timeout(1) puts the
    command in its own process group and signals the group, reaching
    grandchildren. Returns (argv, subprocess-timeout-backstop); the
    backstop only fires if timeout(1) itself wedges. Without a timeout
    binary (non-Linux) fall back to the unwrapped command + plain timeout.
    """
    t = shutil.which("timeout")
    if not t:
        return list(cmd), secs
    return [t, "-k", "30", str(secs), *cmd], secs + 90


def run_audit(playbook: str, limit: str) -> dict:
    """One ansible-playbook report-mode run. Returns a verdict dict."""
    pb_name = Path(playbook).name
    host = limit
    cmd = [ANSIBLE_PLAYBOOK, "-i", "inventory/hosts.yml", playbook,
           "--limit", limit]
    cargv, stimeout = _bounded(cmd, 420)
    try:
        proc = subprocess.run(
            cargv, cwd=str(ANSIBLE_DIR), capture_output=True, text=True,
            timeout=stimeout)
    except FileNotFoundError:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} not found"}
    except subprocess.TimeoutExpired:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} timed out (>420s)"}
    if proc.returncode == 124:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} timed out (>420s)"}

    out = proc.stdout + proc.stderr
    # Any DRIFT-AUDIT line in this run's output belongs to this audit —
    # the playbook= and host= fields may be scrubbed, so don't match them.
    verdicts = DRIFT_RE.findall(out)
    mine = verdicts

    if UNREACHABLE_RE.search(out) and not mine:
        return {"playbook": pb_name, "host": host,
                "status": "unreachable", "detail": "host did not answer"}
    if proc.returncode != 0:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"playbook rc={proc.returncode} (see journal)"}
    if not mine:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": "no DRIFT-AUDIT verdict emitted"}
    drift, detail = mine[-1][2], mine[-1][3].rstrip().rstrip('"')
    detail = detail.replace("$REDACTED$", "…")
    return {"playbook": pb_name, "host": host,
            "status": "drift" if drift == "yes" else "clean",
            "detail": detail}


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    """POST/GET board-api. Returns (status, json|None, err)."""
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "config-drift-audit/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "config-drift-audit/1.0"})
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


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error'."""
    st, payload, _ = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload, err = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {err or payload}"


def comment(card_id: str, text: str) -> bool:
    ok, msg = post("/comment", {"id": card_id, "from": "chaba",
                                "text": text[:500]})
    if not ok:
        sys.stderr.write(f"config-drift-audit: comment failed: {msg}\n")
    return ok


def ensure_card(items: list[dict]) -> bool:
    """Create or reopen the auto card. Returns True when known-open."""
    exists = card_state(CARD_ID)
    names = "; ".join(f"{v['playbook']}@{v['host']} ({v['detail']})"
                      for v in items)[:400]
    if exists == "missing":
        body = {
            "id": CARD_ID,
            "title": "Ansible config drift — codified host config diverged",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "ansible", "config-drift", "audit"],
            "brief": ("Automated drift sweep (scripts/ops/"
                      "config-drift-audit.py) ran the codified host-config "
                      "playbooks in report mode and found divergence. Each "
                      "comment names the playbook/host and the drift "
                      "detail. Converge with the playbook's *_apply run; "
                      "the card auto-closes when green."),
            "note": (f"{len(items)} drifted audit(s): {names}. "
                     "Generated by config-drift-audit — do not dispatch."),
            "help": ("Re-run the named playbook in report mode to "
                     "reproduce, then apply: "
                     + "; ".join(f"{pb} -> -e {var}=true"
                                 for pb, var in APPLY_VARS.items() if var)
                     + ". fleet-health.yml is read-only — investigate "
                     "the host. Playbooks under ansible/playbooks/."),
            "text": "auto-card from config-drift-audit",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"config-drift-audit: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment(CARD_ID,
                    f"[config-drift-audit] drift reappeared — card "
                    f"reopened. {names}")
            return True
        sys.stderr.write(f"config-drift-audit: reopen failed: {msg}\n")
        return False
    return exists == "open"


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
        sys.stderr.write(f"config-drift-audit: state write failed: {e}\n")


def main() -> int:
    ts = datetime.now(ICT).strftime("%Y-%m-%d %H:%M")
    verdicts = [run_audit(pb, lim) for pb, lim in AUDITS]
    done = [v for v in verdicts
            if not (v["status"] == "error"
                    and "not found" in v["detail"])]
    if not done:
        sys.stderr.write("config-drift-audit: no audits completed\n")
        return 1

    drifted = [v for v in verdicts if v["status"] == "drift"]
    errored = [v for v in verdicts if v["status"] == "error"]
    skipped = [v for v in verdicts if v["status"] == "unreachable"]

    signature = sorted(
        f"{v['playbook']}@{v['host']}:{v['status']}:{v['detail']}"
        for v in drifted + errored)
    sig = "|".join(signature)

    st = load_state()
    prev_sig = st.get("signature", "")
    card_open = card_state(CARD_ID) == "open"

    print(f"config-drift-audit {ts}: {len(verdicts)} audits — "
          f"{len(drifted)} drift, {len(errored)} error, "
          f"{len(skipped)} unreachable")
    for v in verdicts:
        print(f"  {v['status']:>11}  {v['playbook']}@{v['host']}"
              f"  {v['detail'][:120]}")

    if drifted or errored:
        card_ok = ensure_card(drifted + errored)
        if card_ok and sig != prev_sig:
            lines = [f"[config-drift-audit {ts}] drift signature changed:"]
            for v in drifted + errored:
                lines.append(f"- {v['playbook']} @ {v['host']}: "
                             f"{v['status']} — {v['detail']}\n"
                             f"  fix: {apply_hint(v)}")
            for v in skipped:
                lines.append(f"- {v['playbook']} @ {v['host']}: "
                             f"unreachable (skipped — portable host "
                             f"asleep is normal)")
            comment(CARD_ID, "\n".join(lines))
        elif card_ok:
            # same drift as last run — heartbeat comment once a day
            last_comment = st.get("last_comment", "")
            today = datetime.now(ICT).strftime("%Y-%m-%d")
            if last_comment != today:
                comment(CARD_ID,
                        f"[config-drift-audit {ts}] still drifting "
                        f"({len(drifted) + len(errored)} item(s)) — "
                        f"unchanged since last alert.")
                st["last_comment"] = today
    else:
        if card_open:
            comment(CARD_ID,
                    f"[config-drift-audit {ts}] all audits clean — "
                    f"closing.")
            ok, msg = post("/action", {"id": CARD_ID, "do": "close",
                                       "from": "chaba"})
            if not ok:
                sys.stderr.write(
                    f"config-drift-audit: auto-close failed: {msg}\n")
        st["last_comment"] = ""

    st["signature"] = sig if (drifted or errored) else ""
    st["last_run"] = ts
    st["verdicts"] = [{k: v[k] for k in ("playbook", "host", "status",
                                         "detail")}
                      for v in verdicts]
    save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
