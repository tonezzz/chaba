#!/usr/bin/env python3
"""ollama-embed-spin-guard — restart the ollama embed runner when it idles hot.

2026-12-27 idc02 load triage: `llama-server --embedding` (ollama container,
bge-m3) burned 100% CPU for 1d11h while `:11434` had zero ESTABLISHED
connections. The log showed /api/embed requests returning 400 — each 400
makes llama-server `srv stop: cancel task`, after which the slot reports
idle but the process keeps spinning. Nothing noticed because the API still
answered on demand.

Each tick (idc02, every 10 min):
  1. Find `llama-server ... --embedding` processes in /proc.
  2. Sample their CPU over SAMPLE_S (default 3s) and count ESTABLISHED
     connections to the ollama port (host `ss` + the container's
     /proc/net/tcp, state 01 on 0x2CAA).
  3. Spin = runner CPU >= MIN_CPU_PCT (default 50%) AND established == 0.
     Track consecutive spins in the state file (~/.local/state/
     ollama-embed-spin-guard.json).
  4. After MIN_STREAK (default 2 = 10-20 min at the 10min cadence):
       --apply (the job default): `systemctl --user restart ollama.service`,
          verify the unit is active, file a deduped board-api /inbox note;
       otherwise: file the deduped inbox note only (report-only).
     The streak resets after firing or as soon as the condition clears.

No runner loaded / CPU below threshold / live connections => clean streak
reset (silent recovery).

Exit 0 on a completed check (findings ride the inbox; --no-alert with
spin or a failed restart exits 1); nonzero only when an alert failed to
file or the restart failed.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get(
    "OLLAMA_SPIN_GUARD_STATE",
    HOME / ".local/state/ollama-embed-spin-guard.json"))
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MIN_CPU_PCT = float(os.environ.get("OLLAMA_SPIN_GUARD_MIN_CPU_PCT", "50"))
MIN_STREAK = int(os.environ.get("OLLAMA_SPIN_GUARD_MIN_STREAK", "2"))
SAMPLE_S = float(os.environ.get("OLLAMA_SPIN_GUARD_SAMPLE_S", "3"))
ALERT_REPEAT_H = float(os.environ.get("OLLAMA_SPIN_GUARD_ALERT_REPEAT_H", "12"))
OLLAMA_PORT = int(os.environ.get("OLLAMA_SPIN_GUARD_PORT", "11434"))
CONTAINER = os.environ.get("OLLAMA_SPIN_GUARD_CONTAINER", "ollama")
UNIT = os.environ.get("OLLAMA_SPIN_GUARD_UNIT", "ollama.service")
LABEL = "Ollama embed runner idle-spin guard"
TAGS = ["ops", "monitor", "embed-pool", "ollama", "ollama-embed-spin-guard"]
COND = "ollama-embed-idle-spin"


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.isoformat()


def parse_ts(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def load_state():
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE)


def file_inbox(text, priority="high"):
    body = {"text": text[:900], "label": LABEL, "priority": priority,
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"ollama-embed-spin-guard: inbox post failed: {e}\n")
        return False


def recently_alerted(st, cond=COND):
    try:
        at = parse_ts((st.get("alerts") or {}).get(cond, ""))
        return bool(at) and (
            now_utc() - at).total_seconds() < ALERT_REPEAT_H * 3600
    except Exception:
        return False


def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _cpu_ticks(pid):
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            tail = f.read().rsplit(b")", 1)[1].split()
        return int(tail[11]) + int(tail[12])
    except (OSError, IndexError, ValueError):
        return None


def find_embed_runners():
    out = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        cmd = _cmdline(pid)
        if "llama-server" in cmd and "--embedding" in cmd:
            out.append((pid, cmd))
    return out


def sample_cpu_pct(pid, seconds):
    before = _cpu_ticks(pid)
    if before is None:
        return None
    hz = os.sysconf("SC_CLK_TCK")
    time.sleep(seconds)
    after = _cpu_ticks(pid)
    if after is None:
        return None
    return 100.0 * (after - before) / hz / seconds


def established_conns(port=OLLAMA_PORT):
    """ESTABLISHED conns to the ollama port (host ss + container netns)."""
    total = 0
    try:
        out = subprocess.run(
            ["ss", "-Htn", "state", "established"],
            capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            if parts[2].endswith(f":{port}") or parts[3].endswith(f":{port}"):
                total += 1
    except Exception:
        pass
    port_hex = f"{port:04X}"
    try:
        out = subprocess.run(
            ["podman", "exec", CONTAINER, "sh", "-c",
             "cat /proc/net/tcp /proc/net/tcp6 2>/dev/null"],
            capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 4 or parts[3] != "01":
                continue
            local_port = parts[1].rsplit(":", 1)[-1]
            peer_port = parts[2].rsplit(":", 1)[-1]
            if local_port == port_hex or peer_port == port_hex:
                total += 1
    except Exception:
        pass
    return total


def restart_ollama():
    try:
        r = subprocess.run(
            ["systemctl", "--user", "restart", UNIT],
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or "restart failed").strip()
        time.sleep(3)
        chk = subprocess.run(
            ["systemctl", "--user", "is-active", UNIT],
            capture_output=True, text=True, timeout=15)
        active = chk.stdout.strip()
        if active != "active":
            return False, f"unit state after restart: {active or 'unknown'}"
        return True, "restarted, unit active"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def main():
    global STATE, BOARD_API
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="restart ollama.service after MIN_STREAK spins")
    ap.add_argument("--no-alert", action="store_true")
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--board-api", default=BOARD_API)
    ap.add_argument("--sample-s", type=float, default=SAMPLE_S)
    args = ap.parse_args()
    STATE = Path(args.state)
    BOARD_API = args.board_api.rstrip("/")

    st = load_state()
    alerts = st.setdefault("alerts", {})
    runners = find_embed_runners()

    if not runners:
        st["spin_streak"] = 0
        if COND in alerts:
            alerts.pop(COND, None)
            print("recovered (silent): runner unloaded")
        save_state(st)
        print("ollama-embed-spin-guard: clean — no llama-server embedding process")
        return 0

    conns = established_conns()
    hot = []
    for pid, cmd in runners:
        pct = sample_cpu_pct(pid, args.sample_s)
        if pct is None:
            continue
        if pct >= MIN_CPU_PCT:
            hot.append((pid, pct, cmd[:120]))

    spinning = bool(hot) and conns == 0
    rc = 0
    if not spinning:
        st["spin_streak"] = 0
        if COND in alerts:
            alerts.pop(COND, None)
            print("recovered (silent)")
        save_state(st)
        print(f"ollama-embed-spin-guard: clean — runners={len(runners)} "
              f"hot={len(hot)} established={conns}")
        return 0

    streak = int(st.get("spin_streak", 0)) + 1
    st["spin_streak"] = streak
    desc = " | ".join(f"pid={p} cpu={c:.1f}%" for p, c, _ in hot)
    print(f"SPIN streak={streak}/{MIN_STREAK} runners={len(runners)} "
          f"established={conns} {desc}")

    if streak < MIN_STREAK:
        save_state(st)
        print(f"ollama-embed-spin-guard: spin not sustained yet "
              f"({streak}/{MIN_STREAK}) — waiting for next tick")
        return 0

    text = (f"ollama-embed-spin-guard on {os.uname().nodename}: llama-server "
            f"--embedding spinning ({desc}) with {conns} ESTABLISHED "
            f"connections to :{OLLAMA_PORT} for {streak} consecutive ticks")
    if args.apply:
        ok, msg = restart_ollama()
        if ok:
            print(f"remediated: {msg}")
            text += f" — restarted {UNIT} ({msg})"
        else:
            rc = 1
            print(f"restart FAILED: {msg}", file=sys.stderr)
            text += f" — restart FAILED ({msg}); manual restart needed"
    else:
        print("report-only (pass --apply to restart ollama.service)")
        if args.no_alert:
            rc = 1
        text += f" — run `systemctl --user restart {UNIT}`"

    if args.no_alert:
        print(f"ALERT {COND}: {text}")
    elif recently_alerted(st):
        print(f"alert muted (deduped): {COND}")
    elif file_inbox(text, "high"):
        alerts[COND] = iso(now_utc())
        print(f"alert filed: {COND}")
    else:
        rc = 1
        print(f"alert FAILED to file: {COND}", file=sys.stderr)

    st["spin_streak"] = 0
    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())
