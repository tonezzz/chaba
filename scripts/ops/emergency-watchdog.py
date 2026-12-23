#!/usr/bin/env python3
"""emergency-watchdog.py — host-local autonomous emergency response.

The piece emergency-brake (OPS-1796, ansible/playbooks/emergency-brake.yml)
cannot cover: the host answers for itself when SSH/ansible is unreachable,
load is too high to answer, or nobody is watching. Runs LOCALLY on each
managed host via a systemd --user timer (every 2 min, deployed by
ansible/playbooks/emergency-watchdog.yml).

Same logic family as emergency-brake but conservative: hysteresis before
acting, alert before response, cooldown per trigger, and a hard NEVER
list derived from ssot.systemd-governance.yml classes.

TRIGGERS (each must fail N consecutive checks — default 3 — before the
episode opens; counters reset on the first healthy check):

  load        1-min loadavg > LOAD_FACTOR x online CPUs
              (default 4x — idc03 4 cores => 16; observed incident loads
              were 8-12 so normal saturation does NOT trip)
  mem         MemAvailable < MEM_PCT % of MemTotal (default 5%)
  disk        / or /home used > DISK_PCT % (default 90%)
  mddb-stall  idc03 only: POST /v1/add probe to mddb-ops takes > 30s
              (the 2026-12-03/04 write-starvation signature; fixed-key
              upsert so the probe leaves exactly one doc). Enabled when
              the hostname is idc03 or EW_Mddb_URL is set.

RESPONSES (escalating; the alert posts on the check that OPENS the
episode, the brake acts on a LATER still-failing check — alert leads by
one cycle; each action is logged and rate-limited by a per-trigger
cooldown, default 30 min):

  1. ALERT: board-api /inbox focus-inbox entry + comment on the
     `emergency-watchdog` auto-card (created on first event). Response
     without alert is invisible; alert without response is noise — both.
  2. brake-batch: `systemctl --user stop` every ACTIVE batch-class user
     unit from the governance class map. Units with timers stay stopped
     until their timer refires or a manual `systemctl --user start`.
  3. brake-inference (load + mddb-stall only): additionally stop
     inference-class user units (ollama & friends) — restores datastore
     CPU share per the OPS-1726 weight table.
  4. disk only: journal vacuum + podman image prune + cache purge
     (uv/pip). No rm outside caches.

NEVER: stop datastore / gateway / interactive class units (the class map
simply does not offer them to the brake), never rm files, never restart
the network — that lane belongs to net-wedge-watchdog (OPS-1636).
System-scope units (tony-dell's ollama) are out of scope for this
user-timer v1 — noted in the playbook header.

State: ~/.local/state/emergency-watchdog/state.json (EW_STATE).
Log:   ~/var/log/emergency-watchdog.log (EW_LOG).
Units: ~/.config/chaba/emergency-watchdog-units.json — rendered by
       ansible/playbooks/emergency-watchdog.yml from
       `systemd-governance.py --class-units --host <h>`.
Board: BOARD_API env or https://idc03.taila0626a.ts.net:10000.

Usage:
  emergency-watchdog.py [--dry-run] [--status]
"""
import argparse
import json
import os
import socket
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

HOME = Path.home()
REPO = Path(os.environ.get(
    "EW_REPO", HOME / "CascadeProjects/chaba"))
STATE = Path(os.environ.get(
    "EW_STATE", HOME / ".local/state/emergency-watchdog/state.json"))
LOG = Path(os.environ.get(
    "EW_LOG", HOME / "var/log/emergency-watchdog.log"))
UNITS_JSON = Path(os.environ.get(
    "EW_UNITS_JSON",
    HOME / ".config/chaba/emergency-watchdog-units.json"))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "emergency-watchdog"
ICT = timezone(timedelta(hours=7))

HYSTERESIS = int(os.environ.get("EW_CHECKS", "3"))
COOLDOWN_MIN = int(os.environ.get("EW_COOLDOWN_MIN", "30"))
LOAD_FACTOR = float(os.environ.get("EW_LOAD_FACTOR", "4"))
MEM_PCT = float(os.environ.get("EW_MEM_PCT", "5"))
DISK_PCT = int(os.environ.get("EW_DISK_PCT", "90"))
MDDB_STALL_S = float(os.environ.get("EW_Mddb_STALL_S", "30"))
MDDB_URL = os.environ.get(
    "EW_Mddb_URL", "http://100.102.134.91:11026").rstrip("/")
MDDB_TIMEOUT_S = float(os.environ.get("EW_Mddb_TIMEOUT_S", "45"))
MDDB_ENABLED_HOSTS = {"idc03"}

TRIGGERS = ("load", "mem", "disk", "mddb-stall")
# Which responses each trigger escalates to (brake-inference only for
# load/mddb-stall per spec).
INFERENCE_TRIGGERS = {"load", "mddb-stall"}


# ------------------------------------------------------------------ util
def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


def log_line(msg: str) -> None:
    line = f"{datetime.now(ICT).isoformat(timespec='seconds')} {msg}"
    print(line)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(line + "\n")
    except Exception as e:
        sys.stderr.write(f"emergency-watchdog: log write failed: {e}\n")


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_name(STATE.name + ".tmp")
        tmp.write_text(json.dumps(st, indent=1))
        tmp.replace(STATE)
    except Exception as e:
        sys.stderr.write(f"emergency-watchdog: state write failed: {e}\n")


def load_units() -> dict:
    """{user:{class:[units]}} rendered by the playbook; {} when absent."""
    try:
        data = json.loads(UNITS_JSON.read_text())
        return data.get("user") or {}
    except Exception:
        return {}


# --------------------------------------------------------------- probes
def read_meminfo() -> dict:
    out = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            out[k.strip()] = int(v.strip().split()[0])  # kB
    except Exception:
        pass
    return out


def probe_load() -> tuple[bool, str]:
    try:
        cores = len(os.sched_getaffinity(0)) or os.cpu_count() or 1
        l1 = os.getloadavg()[0]
        thresh = LOAD_FACTOR * cores
        return l1 > thresh, f"load1={l1:.2f} cores={cores} thresh={thresh:.0f}"
    except Exception as e:
        return False, f"load probe error: {e}"


def probe_mem() -> tuple[bool, str]:
    mi = read_meminfo()
    total, avail = mi.get("MemTotal"), mi.get("MemAvailable")
    if not total or avail is None:
        return False, "meminfo unreadable"
    pct = avail * 100.0 / total
    return pct < MEM_PCT, f"MemAvailable={pct:.1f}% (floor {MEM_PCT}%)"


def probe_disk() -> tuple[bool, str]:
    worst = ""
    tripped = False
    for path in ("/", "/home"):
        try:
            st = os.statvfs(path)
            used = 100.0 * (1 - st.f_bavail / st.f_blocks) if st.f_blocks else 0
        except Exception:
            continue
        worst += f" {path}={used:.0f}%"
        if used > DISK_PCT:
            tripped = True
    return tripped, f"disk:{worst.strip()} (ceil {DISK_PCT}%)"


def probe_mddb() -> tuple[bool, str]:
    """POST a fixed-key /v1/add to mddb-ops; >MDDB_STALL_S = stalled.
    Upsert on a constant key leaves one doc — no probe litter."""
    body = json.dumps({
        "collection": "chaba-watchdog",
        "key": "emergency-watchdog-probe",
        "lang": "en",
        "contentMd": f"emergency-watchdog probe {now_iso()}",
        "meta": {"kind": ["ops-probe"], "source": ["emergency-watchdog"]},
    }).encode()
    req = urllib.request.Request(
        f"{MDDB_URL}/v1/add", data=body,
        headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=MDDB_TIMEOUT_S) as r:
            r.read()
        elapsed = time.monotonic() - t0
    except Exception as e:
        elapsed = time.monotonic() - t0
        return True, f"mddb-ops unreachable/err after {elapsed:.1f}s: {e}"
    stalled = elapsed > MDDB_STALL_S
    return stalled, f"/v1/add {elapsed:.1f}s (stall >{MDDB_STALL_S:.0f}s)"


def evaluate() -> dict:
    """{trigger: (tripped, detail)} — mddb-stall only where enabled."""
    res = {
        "load": probe_load(),
        "mem": probe_mem(),
        "disk": probe_disk(),
    }
    host = socket.gethostname().split(".")[0]
    if host in MDDB_ENABLED_HOSTS or os.environ.get("EW_Mddb_URL"):
        res["mddb-stall"] = probe_mddb()
    return res


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 20):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "emergency-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "emergency-watchdog/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}")
            except Exception:
                return r.status, {}
    except Exception as e:
        return 0, {"error": f"{type(e).__name__}: {e}"}


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {payload.get('error') or payload}"


def file_inbox(text: str) -> bool:
    ok, msg = post("/inbox", {
        "text": text, "label": "emergency-watchdog",
        "priority": "high", "tags": ["ops", "emergency", "watchdog"],
        "owner": "tony"})
    if not ok:
        sys.stderr.write(f"emergency-watchdog: inbox post failed: {msg}\n")
    return ok


def comment(text: str) -> bool:
    ok, msg = post("/comment", {"id": CARD_ID, "from": "chaba",
                                "text": text[:900]})
    if not ok:
        sys.stderr.write(f"emergency-watchdog: comment failed: {msg}\n")
    return ok


def ensure_card() -> bool:
    st, payload = api(f"/card/{CARD_ID}")
    if st == 404:
        ok, msg = post("/card", {
            "id": CARD_ID,
            "title": "emergency-watchdog — autonomous host self-response log",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "emergency", "self-heal", "watchdog"],
            "brief": ("Auto card from scripts/ops/emergency-watchdog.py "
                      "(local per-host watchdog, playbook "
                      "ansible/playbooks/emergency-watchdog.yml). Each "
                      "comment is one trigger episode: hysteresis-opened "
                      "alert, then brake actions. Units stopped by the "
                      "watchdog STAY STOPPED until their timer refires or "
                      "manual `systemctl --user start` — restart them "
                      "after the incident or they silently stay down."),
            "note": "Generated by emergency-watchdog — do not dispatch.",
            "help": ("Runbook: docs/ssot/jobs/infrastructure/"
                     "2026-12-05-emergency-watchdog.yml. Manual dry-run: "
                     "scripts/ops/emergency-watchdog.py --dry-run"),
            "text": "auto-card from emergency-watchdog",
            "from": "chaba",
        })
        return ok or "already exists" in msg
    return st == 200


# --------------------------------------------------------------- actions
def sh(args: list, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def active_user_units(units: list) -> list:
    active = []
    for u in units:
        rc, _ = sh(["systemctl", "--user", "is-active", "--quiet", u])
        if rc == 0:
            active.append(u)
    return active


def brake_batch(units_by_class: dict, dry: bool) -> str:
    targets = units_by_class.get("batch") or []
    active = active_user_units(targets)
    if dry:
        return f"would stop {len(active)}/{len(targets)} active batch units"
    stopped, failed = [], []
    for u in active:
        rc, out = sh(["systemctl", "--user", "stop", u], timeout=120)
        (stopped if rc == 0 else failed).append(u)
    msg = f"brake-batch: stopped {len(stopped)}"
    if failed:
        msg += f", FAILED {len(failed)}: {', '.join(failed[:5])}"
    log_line(msg)
    return msg


def brake_inference(units_by_class: dict, dry: bool) -> str:
    targets = units_by_class.get("inference") or []
    active = active_user_units(targets)
    if dry:
        return f"would stop {len(active)}/{len(targets)} active inference units"
    stopped, failed = [], []
    for u in active:
        rc, out = sh(["systemctl", "--user", "stop", u], timeout=120)
        (stopped if rc == 0 else failed).append(u)
    msg = f"brake-inference: stopped {len(stopped)}"
    if failed:
        msg += f", FAILED {len(failed)}: {', '.join(failed[:5])}"
    log_line(msg)
    return msg


def disk_cleanup(dry: bool) -> str:
    steps = [
        (["journalctl", "--user", "--vacuum-size=200M"], "user journal"),
        (["podman", "image", "prune", "-f"], "podman images"),
        (["uv", "cache", "clean"], "uv cache"),
        (["pip3", "cache", "purge"], "pip cache"),
        (["pip", "cache", "purge"], "pip cache"),
    ]
    done, skipped = [], []
    for args, label in steps:
        if dry:
            rc, _ = sh(["sh", "-c", f"command -v {args[0]}"], timeout=10)
            (done if rc == 0 else skipped).append(label)
            continue
        rc, out = sh(args, timeout=120)
        if rc == 0:
            done.append(label)
        else:
            # tool absent or vacuum found nothing — not fatal
            skipped.append(f"{label}({out[:60]})")
    msg = f"disk-cleanup: {', '.join(done) or 'nothing'}"
    if skipped:
        msg += f"; skipped/failed: {'; '.join(skipped)[:200]}"
    log_line(msg)
    return msg


def respond(trigger: str, units_by_class: dict, dry: bool) -> list:
    """Run the response ladder for a trigger; returns action summaries."""
    actions = []
    if trigger == "disk":
        actions.append(disk_cleanup(dry))
        return actions
    actions.append(brake_batch(units_by_class, dry))
    if trigger in INFERENCE_TRIGGERS:
        actions.append(brake_inference(units_by_class, dry))
    return actions


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="evaluate + print actions; no stops, no board "
                         "writes, no state mutation")
    ap.add_argument("--status", action="store_true",
                    help="print trigger evaluation and exit")
    a = ap.parse_args()
    dry = a.dry_run

    host = socket.gethostname().split(".")[0]
    results = evaluate()
    units_by_class = load_units()
    state = load_state()
    trig_state = state.setdefault("triggers", {})

    if a.status:
        for t in TRIGGERS:
            if t not in results:
                continue
            bad, detail = results[t]
            ts = trig_state.get(t) or {}
            print(f"{t:10s} {'TRIPPED' if bad else 'ok     '} "
                  f"count={ts.get('count', 0)} {detail}")
        return 0

    now = datetime.now(timezone.utc)
    cooldown = timedelta(minutes=COOLDOWN_MIN)

    for trig in TRIGGERS:
        if trig not in results:
            continue
        bad, detail = results[trig]
        ts = trig_state.setdefault(trig, {})
        if not bad:
            if ts.get("count"):
                log_line(f"{trig}: recovered ({detail})")
            ts["count"] = 0
            ts["alerted_count"] = 0
            continue

        ts["count"] = int(ts.get("count", 0)) + 1
        count = ts["count"]
        ts["last_detail"] = detail
        ts["last_seen"] = now_iso()
        log_line(f"{trig}: TRIPPED ({detail}) streak={count}")

        # 1. ALERT — opens the episode, leads the response by a cycle.
        #    Fires once per episode (alerted_count resets on recovery).
        if count >= HYSTERESIS and not ts.get("alerted_count"):
            text = (f"[{now_iso()}] {host} emergency-watchdog: `{trig}` "
                    f"tripped {count} consecutive checks — {detail}. "
                    f"Episode open; brake response arms on the next "
                    f"still-failing check (cooldown {COOLDOWN_MIN}m). "
                    f"Stopped units stay stopped until their timer "
                    f"refires or manual `systemctl --user start`.")
            if dry:
                print(f"DRY-RUN would alert: {text}")
            else:
                card_ok = ensure_card()
                inbox_ok = file_inbox(text)
                if card_ok:
                    comment(text)
                ts["alerted_count"] = count
                ts["last_alert_at"] = now_iso()
                if inbox_ok or card_ok:
                    log_line(f"{trig}: alert posted")
                else:
                    log_line(f"{trig}: alert ATTEMPTED but board-api "
                             "unreachable — episode still armed")
            continue

        # 2. RESPONSE — only after the alert, still failing, cooldown ok.
        last_action = ts.get("last_action_at")
        cooled = True
        if last_action:
            try:
                cooled = (now - datetime.fromisoformat(last_action)
                          ) > cooldown
            except Exception:
                cooled = True
        episode_open = int(ts.get("alerted_count", 0)) > 0
        if episode_open and cooled:
            if dry:
                acts = respond(trig, units_by_class, dry=True)
                for m in acts:
                    print(f"DRY-RUN {trig}: {m}")
                continue
            acts = respond(trig, units_by_class, dry=False)
            summary = "; ".join(acts)
            ts["last_action_at"] = now.isoformat(timespec="seconds")
            ts["last_action"] = summary
            msg = (f"[{now_iso()}] {host} emergency-watchdog: `{trig}` "
                   f"response — {summary}. Units stopped stay stopped "
                   f"until their timer refires or manual "
                   f"`systemctl --user start`.")
            card_ok = ensure_card()
            if card_ok:
                comment(msg)
            inbox_ok = file_inbox(msg)
            log_line(f"{trig}: action — {summary} "
                     f"(board {'ok' if inbox_ok or card_ok else 'UNREACHABLE'})")

    if not dry:
        save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
