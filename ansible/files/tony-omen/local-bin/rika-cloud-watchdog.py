#!/usr/bin/env python3
"""Watchdog for Rika RK600-07B -> rikacloud upload health.

The HMI loses its default route (DHCP/netd flap) which kills the TCP upload
to 39.99.253.232:8899 and the Samkoon tunnel agent. Polls the device over
telnet; re-adds the route if missing, and restarts the HMI app if the
upload socket stays dead. Cloud-direct mode: no DNAT redirect.
"""

import socket
import time
from datetime import datetime, timezone

HMI = ("192.168.31.148", 23)
GW = "192.168.31.1"
CHECK_INTERVAL = 120
APP_RESTART_AFTER_MISSES = 2


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def telnet(cmds, wait=8):
    s = socket.create_connection(HMI, timeout=6)
    s.recv(4096)
    time.sleep(0.4)
    for c in cmds:
        s.sendall((c + "\n").encode())
        time.sleep(0.3)
    time.sleep(wait)
    out = b""
    s.setblocking(False)
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            out += d
    except BlockingIOError:
        pass
    s.close()
    return out.decode(errors="replace")


def check():
    out = telnet(["cat /proc/net/route", "netstat -tn | grep 8899"])
    has_route = "00000000" in out and "011FA8C0" in out
    has_upload = "8899" in out and "ESTABLISHED" in out
    return has_route, has_upload


def fix_route():
    telnet([
        f"route add default gw {GW} dev wlan0",
        f"setprop net.dns1 {GW}",
        "setprop net.dns2 8.8.8.8",
    ])


def restart_app():
    telnet([
        "am force-stop com.android.Samkoonhmi",
        "sleep 3",
        "am start -n com.android.Samkoonhmi/.activity.LoginActivity",
    ], wait=30)


def main():
    log("rika-cloud-watchdog starting (cloud-direct mode)")
    misses = 0
    while True:
        try:
            has_route, has_upload = check()
            if not has_route:
                log("default route missing — re-adding")
                fix_route()
            if not has_upload:
                misses += 1
                log(f"no ESTABLISHED 8899 connection (miss {misses})")
                if misses >= APP_RESTART_AFTER_MISSES:
                    log("restarting Samkoonhmi app")
                    restart_app()
                    misses = 0
            else:
                misses = 0
        except Exception as exc:
            log(f"check failed: {exc}")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
