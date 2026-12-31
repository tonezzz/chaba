#!/data/data/com.termux/files/usr/bin/python3
"""hls-serve.py — read-only HLS file server for the phone-screen cast lane.

Card: phone-screen-to-tv-hls-cast. Canonical copy in the chaba repo at
scripts/host/chaba-phone/hls-serve.py — deployed to ~/hls-serve.py; do
NOT edit on-device.

Serves ONLY GET/HEAD under /hls/* from the cast workdir (live.m3u8 +
seg_*.ts written by cast-hls.sh). No write API, no directory listing,
no other paths — this is the SEC-3569-safe LAN surface: it is a
separate process/bind from phoneapp.py :8000 (which stays
127.0.0.1+tailnet only, NEVER LAN).

Binds: 127.0.0.1 (health probes, on-device checks) + the phone's LAN
IPv4 (what the Chromecast fetches) + tailnet IP (fleet verification).
The LAN IP is re-resolved every 30s; on change the process re-execs so
the bind follows DHCP until Tony's router reservation lands.

Lifecycle: svc.sh leaf gated by require-path ~/cast-hls.on (same flag
as cast-hls.sh) — the flag-watcher thread exits the process ~2s after
the flag is removed, so `cast-tv.sh stop` closes the LAN port.

Env overrides (testing): CAST_HLS_DIR, CAST_HLS_FLAG, CAST_HLS_PORT,
CAST_HLS_BINDS (comma list of bind IPs, skips auto-detect).
"""
import fcntl
import json
import os
import re
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

HLS_DIR = os.environ.get(
    "CAST_HLS_DIR",
    "/sdcard/Android/data/com.termux/files/cast-hls")
FLAG = os.environ.get(
    "CAST_HLS_FLAG", os.path.expanduser("~/cast-hls.on"))
PORT = int(os.environ.get("CAST_HLS_PORT", "8010"))
TAILNET_IP = "100.92.65.6"
BIND_OVERRIDE = os.environ.get("CAST_HLS_BINDS", "")

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ALLOWED_EXT = (".m3u8", ".ts")
CTYPE = {".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t"}


def log(msg):
    print("%s hls-serve[%d] %s" % (
        time.strftime("%Y-%m-%dT%H:%M:%S%z"), os.getpid(), msg),
        flush=True)


def _ifaddr(ifname):
    """IPv4 of an interface via SIOCGIFADDR; None on any failure."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return socket.inet_ntoa(fcntl.ioctl(
            s.fileno(), 0x8915,  # SIOCGIFADDR
            struct.pack("256s", ifname[:15].encode()))[20:24])
    except OSError:
        return None
    finally:
        s.close()


def lan_ip():
    """Best-effort LAN IPv4: prefer wlan*/swlan*/ap_* ifaces; skip
    loopback, tailnet (100.64/10), link-local. None when no candidate."""
    try:
        ifaces = [n for _, n in socket.if_nameindex()]
    except Exception:
        return None
    cands = []
    for n in ifaces:
        if n == "lo" or n.startswith(("tun", "tailscale", "ipsec", "ppp")):
            continue
        ip = _ifaddr(n)
        if not ip or ip.startswith(("127.", "169.254.", "100.")):
            continue
        pri = 0 if n.startswith(("wlan", "swlan", "ap_", "eth", "enx")) else 1
        cands.append((pri, n, ip))
    if not cands:
        return None
    cands.sort()
    return cands[0][2]


def _live_stats():
    pl = os.path.join(HLS_DIR, "live.m3u8")
    try:
        st = os.stat(pl)
        age = round(time.time() - st.st_mtime, 1)
    except OSError:
        age = None
    ts = 0
    try:
        ts = sum(1 for f in os.listdir(HLS_DIR)
                 if f.startswith("seg_") and f.endswith(".ts"))
    except OSError:
        pass
    return age, ts


class Handler(BaseHTTPRequestHandler):
    server_version = "hls-serve/1.0"
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _route(self):
        path = unquote(urlparse(self.path).path)
        if path == "/healthz":
            age, ts = _live_stats()
            self._send(200, json.dumps({
                "ok": True, "lan_ip": lan_ip(), "dir": HLS_DIR,
                "live_age_s": age, "ts_buffered": ts}),
                "application/json")
            return
        if not path.startswith("/hls/"):
            self._send(404, "not found", "text/plain")
            return
        name = path[len("/hls/"):]
        if (not NAME_RE.match(name)
                or ".." in name
                or not name.endswith(ALLOWED_EXT)):
            self._send(404, "not found", "text/plain")
            return
        fp = os.path.join(HLS_DIR, name)
        try:
            real = os.path.realpath(fp)
            if not real.startswith(os.path.realpath(HLS_DIR) + os.sep) \
                    or not os.path.isfile(real):
                raise OSError("not a file")
            with open(real, "rb") as fh:
                body = fh.read()
        except OSError:
            self._send(404, "not found", "text/plain")
            return
        ext = os.path.splitext(name)[1]
        self._send(200, body, CTYPE.get(ext, "application/octet-stream"))

    do_GET = _route
    do_HEAD = _route

    def log_message(self, *a):
        pass


def flag_watcher():
    """Exit ~2s after the cast flag disappears (svc.sh require-gate then
    keeps the leaf dead — no respawn while flag is absent)."""
    while True:
        time.sleep(2)
        if not os.path.exists(FLAG):
            log("flag %s removed — exiting" % FLAG)
            os._exit(0)


def ip_watcher(bound_ip):
    """Re-exec on LAN IP change so the bind follows DHCP."""
    while True:
        time.sleep(30)
        cur = lan_ip()
        if cur and cur != bound_ip:
            log("LAN IP %s -> %s — re-exec to rebind" % (bound_ip, cur))
            try:
                os.execv(sys.executable, [sys.executable] + sys.argv)
            except OSError as e:
                log("re-exec failed: %s" % e)


def main():
    global HLS_DIR
    HLS_DIR = os.path.abspath(HLS_DIR)
    os.makedirs(HLS_DIR, exist_ok=True)

    if BIND_OVERRIDE:
        binds = [b.strip() for b in BIND_OVERRIDE.split(",") if b.strip()]
    else:
        binds = ["127.0.0.1"]
        lip = lan_ip()
        if lip:
            binds.append(lip)
        binds.append(TAILNET_IP)

    servers = []
    for ip in binds:
        try:
            srv = ThreadingHTTPServer((ip, PORT), Handler)
            srv.daemon_threads = True
        except OSError as e:
            log("bind %s:%d failed: %s" % (ip, PORT, e))
            continue
        servers.append((ip, srv))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        log("listening on %s:%d (hls dir %s)" % (ip, PORT, HLS_DIR))

    if not servers:
        log("no binds succeeded — exiting (svc.sh will retry)")
        sys.exit(1)

    threading.Thread(target=flag_watcher, daemon=True).start()
    lip = lan_ip()
    if lip and lip in [ip for ip, _ in servers]:
        threading.Thread(target=ip_watcher, args=(lip,), daemon=True).start()

    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
