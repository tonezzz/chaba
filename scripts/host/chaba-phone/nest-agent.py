#!/data/data/com.termux/files/usr/bin/python3
"""Honor phone-home agent — DevNest pilot (OPS-0061).

Runs inside Termux on the Honor X5d. Three jobs:

1. WATCHDOG — every 60s make sure sshd / phoneapp.py / dcim-sync-loop are
   alive; restart via start-all.sh when missing. Also probes the
   opencode-proxy loopback health (127.0.0.1:4096/global/health) and
   restarts ~/opencode-proxy.sh directly after 3 consecutive non-200s.
   This is the "get control back" path: even if services die, the agent
   revives them on its own tick as long as Termux itself survives.

2. HEARTBEAT — every 15 min POST a one-line status to board-api
   /report (ada-cms-pages session log, slug honor-x5d). Includes last
   GPS fix from telemetry.jsonl.

3. COMMAND CHANNEL — every 2 min GET /card/<CARD>?comms_tail=40 and
   look for comms lines containing "phone-cmd:". Each command runs once
   (dedup by comms index in nest-agent.state.json) and the result is
   POSTed back as a card comment from "honor-x5d". Commands are
   allowlisted; "exec:" runs arbitrary Termux shell for full control —
   card comms are the audit log, so every remote action is recorded.

Usage: python3 ~/nest-agent.py   (nohup; see start-all.sh / boot)
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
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

SERVICES = [
    ("sshd", ["pgrep", "-f", "sshd"]),
    ("phoneapp.py", ["pgrep", "-f", "phoneapp.py"]),
    ("dcim-sync-loop.sh", ["pgrep", "-f", "dcim-sync-loop.sh"]),
]

# opencode-proxy (card opencode-phone-termux-proxy-durable): ~/opencode-proxy.sh
# fronts 127.0.0.1:4096 -> idc02 opencode-serve through the ssh chain
# con01 -> idc02 -> nc 100.123.163.11 4096 (tailnet ACL only lets idc02
# originate :4096, so the final hop must run there). It is a single cheap
# socat process — restarted directly here rather than via full start-all.sh.
PROXY_URL = "http://127.0.0.1:4096/global/health"
PROXY_FAILS_BEFORE_RESTART = 3
proxy_fail_count = 0
proxy_last_code = ""
proxy_script_warned = False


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


def heal():
    dead = []
    for name, pgrep in SERVICES:
        out = sh(" ".join(pgrep) + " | head -1", 5)
        if not out or out.startswith("__ERR__"):
            dead.append(name)
    if dead:
        log(f"watchdog: restarting dead services {dead}")
        sh("bash ~/start-all.sh", 20)
    return dead


def ensure_opencode_proxy():
    """Restart ~/opencode-proxy.sh after consecutive health failures.

    The health URL exercises the whole chain (socat -> ssh con01 ->
    ssh idc02 -> nc -> opencode-serve), so a non-200 can mean a dead
    listener OR a dead upstream hop; a few consecutive misses before
    restarting avoids churn on transient ssh/upstream blips. When the
    script file is absent (proxy never provisioned on this device) we
    warn once and stay quiet."""
    global proxy_fail_count, proxy_last_code, proxy_script_warned
    code = sh(f"curl -s -m 8 -o /dev/null -w '%{{http_code}}' {PROXY_URL} || true", 15).strip()
    proxy_last_code = code or "?"
    if code == "200":
        proxy_fail_count = 0
        return
    if not os.path.exists(os.path.join(HOME, "opencode-proxy.sh")):
        if not proxy_script_warned:
            proxy_script_warned = True
            log("watchdog: ~/opencode-proxy.sh absent — proxy watch disabled")
        return
    proxy_fail_count += 1
    if proxy_fail_count < PROXY_FAILS_BEFORE_RESTART:
        return
    log(f"watchdog: opencode-proxy health {proxy_fail_count}x non-200 "
        f"(last={proxy_last_code}) — restarting")
    proxy_fail_count = 0
    # Bracket-glob patterns: pkill -f matches full cmdlines, and the
    # sh -c wrapper running these very commands contains the literal
    # target text — unescaped patterns would kill the wrapper mid-run.
    sh("pkill -f 'opencode-prox[y].sh' 2>/dev/null; true", 10)
    sh("pkill -f 'socat.*40[9]6' 2>/dev/null; true", 10)
    sh("sleep 1; nohup bash ~/opencode-proxy.sh >>~/opencode-proxy.log 2>&1 &", 10)


def last_gps():
    try:
        if time.time() - os.path.getmtime(TELEMETRY) > 3600:
            return None, None  # telemetry.py retired 2026-12-23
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
        "opencode_proxy_http": proxy_last_code or None,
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
        if name in ("all", ""):
            return sh("bash ~/start-all.sh", 20)
        if name == "agent":
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
        pat = {"sshd": "ssh", "telemetry": "telemetry.py", "phoneapp": "phoneapp.py",
               "dcim": "dcim-sync-loop.sh"}.get(name, name)
        sh(f"pkill -f '{pat}'", 5)
        time.sleep(1)
        return sh("bash ~/start-all.sh", 20)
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
            heal()
            ensure_opencode_proxy()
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
