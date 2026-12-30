#!/data/data/com.termux/files/usr/bin/python3
"""Honor phone-home agent — DevNest pilot (OPS-0061).

Runs inside Termux on the Honor X5d. Three jobs:

1. LAST-RESORT SUPERVISOR CHECK — every 60s verify the svc.sh supervisor
   daemon is alive (it holds ~/.svc-daemon.lock for life, plus a pgrep
   fallback); if dead, run start-all.sh which respawns it under flock.
   svc.sh owns ALL leaf services (sshd, phoneapp.py, telemetry.py,
   opencode-proxy AND this agent — see ~/.chaba-services.conf); this
   agent deliberately does NOT heal() leaf services itself — that was
   the split-brain restart-storm this reconcile removed (OPS-3008).
   opencode-proxy health-watching also moved into svc.sh.

2. HEARTBEAT — every 15 min POST a one-line status to board-api
   /report (ada-cms-pages session log, slug honor-x5d). Includes last
   GPS fix from telemetry.jsonl.

3. COMMAND CHANNEL — every 2 min GET /card/<CARD>?comms_tail=40 and
   look for comms lines containing "phone-cmd:". Each command runs once
   (dedup by comms index in nest-agent.state.json) and the result is
   POSTed back as a card comment from "honor-x5d". Commands are
   allowlisted; "exec:" runs arbitrary Termux shell for full control —
   card comms are the audit log, so every remote action is recorded.

Usage: spawned by svc.sh per ~/.chaba-services.conf (it is a LEAF —
svc.sh owns this agent's respawn; this agent only watches that svc.sh
itself stays alive). Manual run for debugging: python3 ~/nest-agent.py
(pidfile guard prevents doubles).
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

from nest_outbox import Outbox

HOME = os.path.expanduser("~")
BASE = "https://idc03.taila0626a.ts.net:10000"
CARD = "honor-phone-devnest-edge-eval"
STATE = os.path.join(HOME, "nest-agent.state.json")
LOG = os.path.join(HOME, "nest-agent.log")
TELEMETRY = os.path.join(HOME, "telemetry.jsonl")

LOOP_S = 60
CMD_EVERY_S = 120
HB_EVERY_S = 900
MAX_OUT = 3500

# Durable store-and-forward spool (card chaba-phone-store-forward):
# every board-bound POST enqueues here first; the daemon thread flushes
# in order with idempotency keys. Survives kill -9 / CachedFreezer.
outbox = Outbox()

# svc.sh supervisor daemon (OPS-3008 reconcile): single process owning
# every leaf service; holds flock on ~/.svc-daemon.lock for life.
SVC_LOCK = os.path.join(HOME, ".svc-daemon.lock")


def log(msg):
    line = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}"
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def sh(cmd, timeout=30):
    try:
        return subprocess.check_output(cmd, shell=True, timeout=timeout,
                                       stderr=subprocess.STDOUT).decode(errors="replace").strip()
    except Exception as e:
        return f"__ERR__ {e}"


def api(method, path, body=None, timeout=25):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": str(e)}


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"seen_comms": 0}


def save_state(st):
    try:
        json.dump(st, open(STATE, "w"))
    except Exception:
        pass


def supervisor_alive():
    """Last-resort check: is the svc.sh supervisor daemon running?

    Primary signal: pgrep for the daemon cmdline (bracket pattern so the
    probing sh -c wrapper can't self-match). Fallback: flock test on
    ~/.svc-daemon.lock — the daemon holds it for life, so a successful
    non-blocking flock means NO daemon holds it. Either positive => alive.
    """
    out = sh("pgrep -f 'svc[.]sh' | head -1", 5)
    if out and not out.startswith("__ERR__"):
        return True
    # flock -n succeeds (rc 0, empty output) only when the lock is FREE.
    out = sh(f"bash -c 'exec 9>>{SVC_LOCK}; flock -n 9 || exit 1; exit 0'", 5)
    return out.startswith("__ERR__")


def ensure_supervisor():
    """If svc.sh is dead, run start-all.sh (flock-serialized -> spawns the
    daemon, which re-adopts any surviving leaves). This is the ONLY
    restart path left in this agent — leaf services belong to svc.sh."""
    if not supervisor_alive():
        log("watchdog: svc.sh supervisor dead — running start-all.sh")
        sh("bash ~/start-all.sh", 20)


def last_gps():
    try:
        if time.time() - os.path.getmtime(TELEMETRY) > 3600:
            return None, None  # stale telemetry = treat as no fix
        with open(TELEMETRY, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 8192))
            tail = f.read().decode(errors="replace").strip().splitlines()
        for line in reversed(tail):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("gps"):
                return d["gps"], d.get("ts")
            if d.get("wifi_ip"):
                return None, d.get("ts")
    except Exception:
        pass
    return None, None


def status_blob():
    bat = sh("termux-battery-status", 10)
    try:
        bat = json.loads(bat)
    except Exception:
        bat = {}
    wifi = sh("termux-wifi-connectioninfo", 10)
    try:
        wifi = json.loads(wifi)
    except Exception:
        wifi = {}
    up = sh("uptime -p 2>/dev/null || uptime", 5)
    gps, gts = last_gps()
    return {
        "dev": "honor-naa-lx2",
        "batt_pct": bat.get("percentage"),
        "batt_status": bat.get("status"),
        "batt_temp_c": bat.get("temperature"),
        "wifi_ip": wifi.get("ip"),
        "wifi_rssi": wifi.get("rssi"),
        "uptime": up,
        "last_gps": gps,
        "last_telemetry": gts,
        "svc_supervisor": "alive" if supervisor_alive() else "dead",
        "outbox": outbox.stats(),
    }


def heartbeat():
    s = status_blob()
    note = (f"alive batt={s['batt_pct']}% "
            f"ip={s['wifi_ip']} rssi={s['wifi_rssi']} "
            f"gps={s['last_gps']} ts={datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    body = {
        "slug": "honor-x5d", "title": "Honor X5d phone-home agent",
        "status": "running", "kind": "device", "host": "honor-x5d",
        "from": "honor-x5d", "comms": note}
    # coalesce: only the newest queued beat matters — periodic state.
    outbox.enqueue("job-heartbeat", "/job", body, coalesce=True)
    log("heartbeat enqueued -> /job")


def run_cmd(text):
    """Execute one allowlisted phone-cmd. Returns result string."""
    parts = text.strip().split(None, 1)
    c = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""
    if c == "status":
        return json.dumps(status_blob(), ensure_ascii=False)
    if c == "location":
        out = sh("termux-location -p gps -r once", 40)
        if not out or out.startswith("__ERR__") or "latitude" not in out:
            out = sh("termux-location -p network -r once", 30)
        return out[:MAX_OUT]
    if c == "photo":
        cam = arg.strip() or "0"
        fn = os.path.join(HOME, f"capture-{int(time.time())}.jpg")
        out = sh(f"termux-camera-photo -c {cam} {fn}", 30)
        if os.path.exists(fn):
            return f"photo saved {fn} ({os.path.getsize(fn)} B); termux output: {out[:200]}"
        return f"photo failed: {out[:500]}"
    if c == "mic":
        try:
            sec = max(1, min(120, int(arg or "10")))
        except ValueError:
            sec = 10
        fn = os.path.join(HOME, f"rec-{int(time.time())}.m4a")
        out = sh(f"termux-microphone-record -f {fn} -l {sec} -e aac", sec + 20)
        if os.path.exists(fn):
            return f"mic recorded {sec}s -> {fn} ({os.path.getsize(fn)} B); {out[:200]}"
        return f"mic failed: {out[:500]}"
    if c == "nmap":
        target = arg.strip() or "192.168.2.0/24"
        out = sh(f"nmap -sn {target}", 180)
        return out[-MAX_OUT:]
    if c == "restart":
        name = arg.strip()
        if name == "":
            return sh("bash ~/start-all.sh", 20)
        if name in ("all", "svc", "supervisor"):
            # Bounce the whole supervisor: kill daemon -> start-all.sh
            # respawns it (flock-serialized; leaves are re-adopted).
            # Bracket pattern: the probing sh -c wrapper must not
            # self-match and die before start-all.sh runs.
            sh("pkill -f 'svc[.]sh' 2>/dev/null; true", 5)
            time.sleep(1)
            return sh("bash ~/start-all.sh", 20)
        if name in ("agent", "nest"):
            # Self-restart in place (execv keeps the pid -> pidfile stays
            # valid). Cheaper and more reliable than kill+svc.sh-respawn,
            # and this command can still post its result.
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
        # Leaf restart: kill it; svc.sh owns the respawn (~10s tick,
        # backoff/cooldown per ~/.chaba-services.conf). We only ensure
        # the supervisor itself is alive via start-all.sh.
        pat = {"sshd": "sshd", "telemetry": "telemetry[.]py",
               "phoneapp": "phoneapp[.]py",
               "dcim": "dcim-sync-loop[.]sh",
               "proxy": "opencode-proxy"}.get(name, name)
        if not pat:
            return "restart: empty pattern refused"
        sh(f"pkill -f '{pat}' 2>/dev/null; true", 5)
        time.sleep(1)
        sh("bash ~/start-all.sh", 20)
        return f"killed '{name}' — svc.sh respawns leaves on its next tick"
    if c == "wake":
        return sh("termux-wake-lock", 5) or "wake-lock held"
    if c == "exec":
        return sh(arg, 120)[-MAX_OUT:]
    return f"unknown command '{c}' — allowlist: status location photo mic nmap restart wake exec"


def poll_commands(st):
    code, d = api("GET", f"/card/{CARD}?comms_tail=40", timeout=25)
    if code != 200:
        return
    comms = (d.get("card") or {}).get("comms") or []
    seen = int(st.get("seen_comms", 0))
    # comms_tail truncates from the front; index tracking is only safe
    # when the list grows monotonically. Rebuild seen set by 'at' stamps.
    seen_keys = set(st.get("seen_keys", []))
    new_cmds = []
    for i, cm in enumerate(comms):
        text = str(cm.get("text") or "")
        key = f"{cm.get('at')}|{cm.get('from')}|{hash(text) & 0xffffffff}"
        if "phone-cmd:" in text and key not in seen_keys:
            seen_keys.add(key)
            new_cmds.append(text.split("phone-cmd:", 1)[1].strip())
    st["seen_comms"] = len(comms)
    st["seen_keys"] = list(seen_keys)[-200:]
    save_state(st)
    for cmd in new_cmds[-5:]:  # safety cap per poll
        log(f"cmd: {cmd[:120]}")
        try:
            result = run_cmd(cmd)
        except Exception as e:
            result = f"__EXC__ {e}"
        outbox.enqueue("phone-cmd-result", "/comment",
                       {"id": CARD, "from": "chaba",
                        "text": f"[honor-x5d] phone-cmd `{cmd[:120]}`:\n{result[:MAX_OUT]}"})
        log("cmd result enqueued -> /comment")
        time.sleep(1)


PIDFILE = os.path.join(HOME, "nest-agent.pid")


def single_instance():
    try:
        old = int(open(PIDFILE).read().strip())
        if old != os.getpid():
            try:
                os.kill(old, 0)
                log(f"another nest-agent alive (pid {old}) — exiting")
                sys.exit(0)
            except OSError:
                pass
    except Exception:
        pass
    try:
        open(PIDFILE, "w").write(str(os.getpid()))
    except Exception:
        pass


def main():
    single_instance()
    log("nest-agent start")
    outbox.start()
    sh("termux-wake-lock", 5)
    st = load_state()
    last_hb = 0
    last_cmd = 0
    while True:
        try:
            ensure_supervisor()
            now = time.time()
            if now - last_cmd >= CMD_EVERY_S:
                poll_commands(st)
                last_cmd = now
            if now - last_hb >= HB_EVERY_S:
                heartbeat()
                last_hb = now
        except Exception as e:
            log(f"loop error: {e}")
        time.sleep(LOOP_S)


if __name__ == "__main__":
    main()
