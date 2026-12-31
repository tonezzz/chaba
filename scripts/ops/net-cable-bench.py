#!/usr/bin/env python3
"""net-cable-bench.py — fleet cable & bandwidth benchmark (card
network-cable-speed-bench-tool, SYS-3649).

Turns the ad-hoc wired-cable diagnostics (the 2026-08-19 eno1 DHCP job and
the 2026-12-28 Archer C5 drift incident) into one reusable probe:

  L1 health     — ethtool negotiated speed/duplex, link-partner advertised
                  modes (100M vs 1G), kernel downshift/carrier-flap count,
                  pre/post NIC error deltas (rx_crc_errors, rx_errors,
                  tx_errors, align_errors, rx_missed, tx_dropped,
                  collisions) across the traffic-generating sections.
  L2/L3 guard   — wired NIC must win `ip -4 route get` AND `ip -6 route get`
                  over Wi-Fi (catches the metric-30000 / IPv6-disabled
                  traps); default gateway must ARP-resolve inside the home
                  192.168.2.0/24 net.
  Latency       — 20-packet ping bound to the wired iface (-I) to the
                  gateway and a LAN peer.
  Throughput    — Cloudflare 50 MB download x3 / upload x2 (--mode wan).

Modes: l1 (health+routing only, zero traffic) | lan (l1 + pings, default)
| wan (everything incl. Cloudflare) | all (alias for wan).

Targets: local (default) or any ssh alias via --host (the same probe
payload runs remotely over `ssh <host> python3 -`).

Output: human table on stdout by default; --json emits the full result
document; --out FILE also writes it. --save-baseline <tag> stores a
baseline JSON under --baseline-dir (default reports/net-cable-bench/);
--compare <file> runs a fresh bench and prints a Before/After table with
per-metric PASS/WARN/FAIL verdicts.

Usage:
  net-cable-bench.py                          # local, mode=lan
  net-cable-bench.py --mode wan               # + Cloudflare throughput
  net-cable-bench.py --host tony-omen --mode wan
  net-cable-bench.py --iface enp1s0 --peer 192.168.2.67
  net-cable-bench.py --save-baseline good-cable
  net-cable-bench.py --compare reports/net-cable-bench/baseline-<h>-good-cable.json
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

# --------------------------------------------------------------------------
# Probe payload — runs ON THE TARGET (local `python3 -` or
# `ssh <host> python3 -`). Config arrives base64'd in sys.argv[1]
# (NCB_CONFIG env fallback). Stdout must stay clean: exactly one JSON
# document is printed at the end.
# --------------------------------------------------------------------------
PROBE = r'''
import ipaddress, json, os, re, subprocess, sys, tempfile, time
import base64


def _cfg():
    if len(sys.argv) > 1 and sys.argv[1]:
        try:
            return json.loads(base64.b64decode(sys.argv[1]).decode())
        except Exception:
            pass
    return json.loads(os.environ.get("NCB_CONFIG", "{}"))


CFG = _cfg()
MODE = CFG.get("mode", "lan")
COUNT = int(CFG.get("count", 20))
HOME_CIDR = CFG.get("home_cidr", "192.168.2.0/24")
WINDOW_H = float(CFG.get("window_hours", 24))
WAN_BYTES = int(CFG.get("wan_bytes", 50 * 1024 * 1024))
WAN_DL = int(CFG.get("wan_dl", 3))
WAN_UL = int(CFG.get("wan_ul", 2))
WAN_DL_URL = CFG.get(
    "wan_dl_url",
    "https://speed.cloudflare.com/__down?bytes=%d" % WAN_BYTES)
WAN_UL_URL = CFG.get("wan_ul_url", "https://speed.cloudflare.com/__up")
V4_TARGET = CFG.get("v4_target", "1.1.1.1")
V6_TARGET = CFG.get("v6_target", "2606:4700:4700::1111")

R = {"tool": "net-cable-bench/1.0",
     "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
     "mode": MODE, "hostname": os.uname().nodename,
     "window_hours": WINDOW_H}


def sh(cmd, timeout=30):
    try:
        p = subprocess.run(["bash", "-c", cmd], capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except Exception as e:
        return -1, "", "%s: %s" % (type(e).__name__, e)


def rf(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return None


VIRT_RE = re.compile(
    r"^(lo|tailscale|docker|br-|veth|cni|podman|libvirt|lxc|tun|tap|wg|zt|"
    r"vmnet|vboxnet|ifb|gre|gtp|ip6|sit|ipip|ip_vti|dummy|macvlan|ipvlan|"
    r"nlmon|teql|erspan|vxlan|geneve|ppp|slip|bond|team|fwknop|"
    r"ip6gre|ip6tnl|sit0|ip6_vti)")


def classify(ifaces):
    out = {}
    for name in ifaces:
        base = "/sys/class/net/" + name
        wifi = (os.path.isdir(base + "/wireless")
                or os.path.exists(base + "/phy80211")
                or re.match(r"^(wl|wifi|wlan)", name) is not None)
        virt = (VIRT_RE.match(name) is not None
                and not os.path.exists(base + "/device"))
        out[name] = {
            "wifi": wifi,
            "virtual": virt or name == "lo",
            "carrier": rf(base + "/carrier"),
            "operstate": rf(base + "/operstate"),
            "device": os.path.exists(base + "/device"),
        }
    return out


def pick_iface(info, want):
    if want:
        return want if want in info else None
    cands = [n for n, d in info.items()
             if not d["wifi"] and not d["virtual"] and d["device"]
             and d["carrier"] == "1" and d["operstate"] == "up"]
    pref = [n for n in cands if re.match(r"^(eno|enp|ens|eth|enx)", n)]
    rest = sorted(n for n in cands if n not in pref)
    ordered = pref + rest
    return ordered[0] if ordered else None


def parse_ethtool(text):
    info = {"partner_modes": [], "advertised_modes": [],
            "supported_modes": [], "speed": None, "duplex": None,
            "link_detected": None}
    lines = text.splitlines()

    def grab(key, field):
        for i, ln in enumerate(lines):
            if ln.strip().startswith(key + ":"):
                same = ln.split(":", 1)[1].strip()
                modes = same.split() if same else []
                j = i + 1
                while j < len(lines):
                    s = lines[j].strip()
                    if ":" in s:
                        break
                    modes += s.split()
                    j += 1
                info[field] = [m for m in modes if "/" in m]
                return
    grab("Link partner advertised link modes", "partner_modes")
    grab("Advertised link modes", "advertised_modes")
    grab("Supported link modes", "supported_modes")
    m = re.search(r"^\s*Speed:\s*(\d+)\s*Mb/s", text, re.M)
    if m:
        info["speed"] = int(m.group(1))
    m = re.search(r"^\s*Duplex:\s*(\S+)", text, re.M)
    if m:
        info["duplex"] = m.group(1)
    m = re.search(r"Link detected:\s*(\S+)", text)
    if m:
        info["link_detected"] = m.group(1).lower() == "yes"
    return info


STAT_CANDIDATES = {
    "rx_crc_errors": ["rx_crc_errors"],
    "rx_errors": ["rx_errors"],
    "tx_errors": ["tx_errors"],
    "align_errors": ["rx_align_errors", "align_errors"],
    "rx_missed": ["rx_missed_errors", "rx_missed"],
    "tx_dropped": ["tx_dropped"],
    "collisions": ["collisions"],
}


def read_errors(iface):
    raw = {}
    sdir = "/sys/class/net/%s/statistics" % iface
    try:
        for f in os.listdir(sdir):
            v = rf(os.path.join(sdir, f))
            try:
                raw[f] = int(v)
            except (TypeError, ValueError):
                pass
    except Exception:
        pass
    rc, so, _se = sh("ethtool -S %s 2>/dev/null" % iface, timeout=15)
    if rc == 0:
        for ln in so.splitlines():
            m = re.match(r"\s*([A-Za-z_][\w]*):\s*(-?\d+)", ln)
            if m:
                raw.setdefault(m.group(1), int(m.group(2)))
    canon = {}
    for k, cands in STAT_CANDIDATES.items():
        canon[k] = next((raw[c] for c in cands if c in raw), None)
    return canon


def kernel_link_events(iface, hours):
    out = ""
    src = ""
    for cmd in ("journalctl -k --since '-%dh' --no-pager -q -o cat"
                % int(hours), "dmesg -T"):
        rc, so, _se = sh(cmd, timeout=45)
        if rc == 0 and so.strip():
            out, src = so, cmd.split()[0]
            break
    if not out:
        return {"flaps": None, "up_speeds": [], "source": None,
                "note": "kernel log unreadable (journalctl/dmesg denied)"}
    downs = ups = 0
    speeds = []
    samples = []
    for ln in out.splitlines():
        if iface not in ln or "UFW" in ln:
            continue
        if not re.search(r"(?i)(link is (up|down)|nic link|"
                         r"carrier (off|lost)|link (up|down)\b)", ln):
            continue
        low = ln.lower()
        if "down" in low:
            downs += 1
        elif "up" in low:
            ups += 1
            m = re.search(r"(\d+)\s*mbps", low)
            if m:
                speeds.append(int(m.group(1)))
        if len(samples) < 5:
            samples.append(ln.strip()[:160])
    return {"flaps": downs + ups, "downs": downs, "ups": ups,
            "up_speeds": speeds, "samples": samples, "source": src}


def route_get(family, target):
    rc, so, se = sh("ip -%s route get %s 2>&1" % (family, target),
                    timeout=10)
    text = (so + se).strip()
    m = re.search(r"\bdev\s+(\S+)", text)
    via = re.search(r"\bvia\s+(\S+)", text)
    return {"ok": bool(m), "dev": m.group(1) if m else None,
            "via": via.group(1) if via else None,
            "raw": text.splitlines()[0][:200] if text else "",
            "rc": rc}


def default_routes(family):
    _rc, so, _se = sh("ip -%s route show default 2>/dev/null" % family,
                      timeout=10)
    routes = []
    for ln in so.splitlines():
        p = ln.split()
        r = {"via": None, "dev": None, "metric": 0, "proto": ""}
        for i, tok in enumerate(p):
            if tok in ("via", "dev", "proto") and i + 1 < len(p):
                r[tok] = p[i + 1]
            elif tok == "metric" and i + 1 < len(p):
                try:
                    r["metric"] = int(p[i + 1])
                except ValueError:
                    pass
        if r["dev"] or r["via"]:
            routes.append(r)
    routes.sort(key=lambda r: r["metric"])
    return routes


def arp_entry(ip, prefer_dev=None):
    _rc, so, _se = sh("ip neigh show %s 2>/dev/null" % ip, timeout=10)
    best = None
    for ln in so.splitlines():
        p = ln.split()
        if len(p) < 3 or p[0] != ip:
            continue
        d = {"dev": None, "lladdr": None, "state": p[-1]}
        for i, tok in enumerate(p):
            if tok == "dev" and i + 1 < len(p):
                d["dev"] = p[i + 1]
            elif tok == "lladdr" and i + 1 < len(p):
                d["lladdr"] = p[i + 1]
        if prefer_dev and d["dev"] == prefer_dev:
            return d
        if best is None:
            best = d
    return best


def ping(iface, target, count):
    if not target:
        return None
    rc, so, se = sh("ping -I %s -c %d -i 0.2 -W 2 %s 2>&1"
                    % (iface, count, target), timeout=count * 2 + 40)
    text = so + se
    res = {"target": target, "iface": iface, "sent": count}
    m = re.search(r"(\d+) packets transmitted, (\d+) received,"
                  r"\s*([\d.]+)% packet loss", text)
    if m:
        res.update(sent=int(m.group(1)), received=int(m.group(2)),
                   loss_pct=float(m.group(3)))
    m = re.search(r"rtt min/avg/max/mdev = "
                  r"([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", text)
    if m:
        res.update(rtt_min=float(m.group(1)), rtt_avg=float(m.group(2)),
                   rtt_max=float(m.group(3)), rtt_mdev=float(m.group(4)))
    if "loss_pct" not in res:
        tail = text.strip().splitlines()
        res["error"] = (tail[-1][:160] if tail else "no ping output")
    return res


def iface_addr4(iface, prefer_cidr=None):
    """Global-scope IPv4 on iface (preferring prefer_cidr / HOME_CIDR when set)."""
    if prefer_cidr is None:
        prefer_cidr = HOME_CIDR
    net = None
    if prefer_cidr:
        try:
            net = ipaddress.ip_network(prefer_cidr, strict=False)
        except ValueError:
            net = None
    _rc, so, _se = sh("ip -4 -o addr show dev %s 2>/dev/null" % iface,
                      timeout=10)
    candidates = []
    for ln in so.splitlines():
        p = ln.split()
        if "inet" in p:
            try:
                i = p.index("inet")
                addr = p[i + 1].split("/")[0]
                ip_obj = ipaddress.ip_address(addr)
                if "scope" not in ln or "global" in ln:
                    if net is not None and ip_obj in net:
                        return addr
                    candidates.append(addr)
            except (ValueError, IndexError):
                continue
    return candidates[0] if candidates else None


def wan_speed(url, upload_path=None, timeout=300, bind=None):
    # upload runs must read %{speed_upload} — %{speed_download} measures
    # the (tiny) response body, not the request payload. `bind` pins the
    # source address so the test follows the wired iface's route even
    # when Wi-Fi wins the default route.
    metric = "speed_upload" if upload_path else "speed_download"
    if bind:
        v4_flag = "-4 " if ("." in bind and ":" not in bind) else ""
        iface_opt = " %s--interface %s " % (v4_flag, bind)
    else:
        iface_opt = " "
    if upload_path:
        w = ("curl -sS -o /dev/null --max-time %d --connect-timeout 10 "
             "-w '%%{%s} %%{time_total}'%s"
             "-X POST --data-binary @%s '%s'"
             % (timeout, metric, iface_opt, upload_path, url))
    else:
        w = ("curl -sS -o /dev/null --max-time %d --connect-timeout 10 "
             "-w '%%{%s} %%{time_total}'%s'%s'"
             % (timeout, metric, iface_opt, url))
    rc, so, se = sh(w, timeout=timeout + 30)
    if rc != 0:
        return {"mbps": None,
                "error": ((se or so).strip() or ("curl rc=%d" % rc))[:160]}
    parts = so.strip().split()
    try:
        speed_bps = float(parts[0])
        t = float(parts[1]) if len(parts) > 1 else None
    except (ValueError, IndexError):
        return {"mbps": None,
                "error": ((so + se).strip() or "curl failed")[:160]}
    return {"mbps": round(speed_bps * 8 / 1e6, 1), "seconds": t}


def wan_test(iface):
    bind = iface_addr4(iface)
    out = {"dl_mbps": [], "ul_mbps": [], "dl_reps": WAN_DL,
           "ul_reps": WAN_UL, "bytes": WAN_BYTES,
           "bound_src": bind}
    for _ in range(WAN_DL):
        r = wan_speed(WAN_DL_URL, bind=bind)
        out["dl_mbps"].append(r.get("mbps"))
        if r.get("error"):
            out.setdefault("errors", []).append("dl: " + r["error"])
    up = None
    try:
        fd, up = tempfile.mkstemp(prefix="ncb-up-")
        with os.fdopen(fd, "wb") as f:
            chunk = b"\0" * (1024 * 1024)
            full, rem = divmod(WAN_BYTES, 1024 * 1024)
            for _ in range(full):
                f.write(chunk)
            if rem:
                f.write(b"\0" * rem)
    except Exception as e:
        out.setdefault("errors", []).append("upload tmpfile: %s" % e)
    if up:
        for _ in range(WAN_UL):
            r = wan_speed(WAN_UL_URL, upload_path=up, bind=bind)
            out["ul_mbps"].append(r.get("mbps"))
            if r.get("error"):
                out.setdefault("errors", []).append("ul: " + r["error"])
        try:
            os.unlink(up)
        except OSError:
            pass
    vals = [v for v in out["dl_mbps"] if v is not None]
    out["dl_avg"] = round(sum(vals) / len(vals), 1) if vals else None
    vals = [v for v in out["ul_mbps"] if v is not None]
    out["ul_avg"] = round(sum(vals) / len(vals), 1) if vals else None
    return out


def probe_main():
    try:
        return _probe_main()
    except Exception as e:
        print(json.dumps({"tool": "net-cable-bench/1.0",
                          "error": "%s: %s" % (type(e).__name__, e)}))
        return 0


def _probe_main():
    ifaces = sorted(os.listdir("/sys/class/net"))
    info = classify(ifaces)
    want = CFG.get("iface")
    wifi_ifaces = sorted(n for n, d in info.items() if d["wifi"])
    wired = pick_iface(info, want)
    R["iface"] = {"wired": wired, "wifi": wifi_ifaces, "requested": want}
    if want and want not in info:
        R["iface"]["error"] = "no such interface"
        print(json.dumps(R))
        return 0
    if not wired:
        R["l1"] = {"error": "no wired NIC with carrier"}
        R["routes"] = {"error": "no wired iface"}
        print(json.dumps(R))
        return 0

    iface = wired

    # ---- L1: ethtool -------------------------------------------------------
    l1 = {"iface": iface}
    l1["carrier"] = (rf("/sys/class/net/%s/carrier" % iface) == "1"
                     if os.path.exists("/sys/class/net/%s/carrier" % iface)
                     else None)
    rc, so, se = sh("command -v ethtool >/dev/null 2>&1 && "
                    "ethtool %s 2>&1" % iface, timeout=15)
    if rc != 0 or "Settings for" not in so:
        l1["ethtool"] = {"error": ((se or so).strip()
                                   or "ethtool unavailable")[:160]}
        l1.update(speed_mbps=None, duplex=None, link_detected=None,
                  partner_modes=[], partner_1g=None)
    else:
        et = parse_ethtool(so)
        l1["ethtool"] = {"raw_ok": True}
        l1.update(speed_mbps=et["speed"], duplex=et["duplex"],
                  link_detected=et["link_detected"],
                  partner_modes=et["partner_modes"],
                  advertised_modes=et["advertised_modes"])
        pm = et["partner_modes"]
        l1["partner_1g"] = (any(m.startswith("1000baseT") for m in pm)
                            if pm else None)
        if pm:
            speeds = []
            for m in pm:
                mm = re.match(r"(\d+)baseT", m)
                if mm:
                    speeds.append(int(mm.group(1)))
            l1["partner_max_mbps"] = max(speeds) if speeds else None
    R["l1"] = l1
    R["l1"].update(kernel_link_events(iface, WINDOW_H))

    # ---- pre-traffic error snapshot ---------------------------------------
    errors_pre = read_errors(iface)

    # ---- L2/L3 routing guard ----------------------------------------------
    routes = {"iface": iface, "wifi_ifaces": wifi_ifaces}
    routes["v4"] = route_get("4", V4_TARGET)
    routes["v6"] = route_get("6", V6_TARGET)
    routes["defaults_v4"] = default_routes("4")
    routes["defaults_v6"] = default_routes("6")
    routes["wired_wins_v4"] = (routes["v4"]["dev"] == iface
                               if routes["v4"]["ok"] else None)
    routes["wired_wins_v6"] = (routes["v6"]["dev"] == iface
                               if routes["v6"]["ok"] else None)
    gw = None
    for r in routes["defaults_v4"]:
        if r.get("via"):
            gw = r["via"]
            break
    gw = CFG.get("gateway_override") or gw
    routes["gateway"] = gw
    if gw:
        try:
            routes["gateway_in_home"] = ipaddress.ip_address(
                gw) in ipaddress.ip_network(HOME_CIDR)
        except ValueError:
            routes["gateway_in_home"] = None
        sh("ping -c1 -W1 %s >/dev/null 2>&1" % gw, timeout=8)
        routes["arp"] = arp_entry(gw, prefer_dev=iface)
    R["routes"] = routes

    # ---- latency ------------------------------------------------------------
    if MODE in ("lan", "wan", "all"):
        peer = CFG.get("peer")
        if peer is None:
            peer = "192.168.2.200"
        R["ping"] = {
            "gateway": ping(iface, gw, COUNT) if gw else None,
            "peer": ping(iface, peer, COUNT) if peer else None,
            "count": COUNT,
        }
    else:
        R["ping"] = {"skipped": "mode=l1"}

    # ---- WAN throughput ------------------------------------------------------
    if MODE in ("wan", "all"):
        R["wan"] = wan_test(iface)
    else:
        R["wan"] = {"skipped": "mode!=wan"}

    # ---- post-traffic error snapshot + deltas ---------------------------------
    errors_post = read_errors(iface)
    delta = {}
    for k in errors_pre:
        a, b = errors_pre.get(k), errors_post.get(k)
        delta[k] = (b - a) if (a is not None and b is not None) else None
    R["l1"]["errors_pre"] = errors_pre
    R["l1"]["errors_post"] = errors_post
    R["l1"]["errors_delta"] = delta

    print(json.dumps(R))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(probe_main())
    except Exception as e:
        print(json.dumps({"tool": "net-cable-bench/1.0",
                          "error": "%s: %s" % (type(e).__name__, e)}))
        sys.exit(0)
'''

# ---------------------------------------------------------------------------
# Local orchestration
# ---------------------------------------------------------------------------
REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
DEFAULT_BASELINE_DIR = os.path.join(REPO, "reports", "net-cable-bench")

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "StrictHostKeyChecking=accept-new"]
LOCAL_TARGETS = (None, "", "local", "localhost", "-")


def run_probe(target: str, cfg: dict, timeout: int) -> dict:
    """Execute the probe payload locally or over ssh; return result dict."""
    b64 = base64.b64encode(json.dumps(cfg).encode()).decode()
    env = dict(os.environ)
    env["NCB_CONFIG"] = json.dumps(cfg)
    if target in LOCAL_TARGETS:
        cmd = [sys.executable, "-", b64]
    else:
        cmd = ["ssh"] + SSH_OPTS + [target, "python3", "-", b64]
    try:
        r = subprocess.run(cmd, input=PROBE, capture_output=True,
                           text=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "probe timed out after %ds" % timeout,
                "target": target}
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, e), "target": target}
    out = (r.stdout or "").strip()
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                doc = json.loads(line)
                doc["target"] = ("local" if target in LOCAL_TARGETS
                                 else target)
                doc["rc"] = r.returncode
                return doc
            except json.JSONDecodeError:
                continue
    return {"error": "no JSON from probe (rc=%d): %s"
            % (r.returncode, (r.stderr or out)[-300:]),
            "target": target, "rc": r.returncode}


def probe_timeout(cfg: dict) -> int:
    wan = cfg.get("mode") in ("wan", "all")
    reps = (int(cfg.get("wan_dl", 3)) + int(cfg.get("wan_ul", 2))) \
        if wan else 0
    nbytes = int(cfg.get("wan_bytes", 50 << 20))
    est = 120 + reps * (nbytes / 500000.0)  # ~4 Mbit/s floor per rep
    return int(min(max(est, 300), 1800))


# ---------------------------------------------------------------------------
# Evaluation — checks + verdict (shared by display, baseline, compare)
# ---------------------------------------------------------------------------
SEV = {"PASS": 0, "WARN": 1, "FAIL": 2}


def evaluate(res: dict) -> dict:
    """Attach checks[] + verdict to a probe result doc (mutates+returns)."""
    checks = []

    def chk(name, verdict, detail):
        checks.append({"name": name, "verdict": verdict,
                       "detail": detail})

    l1 = res.get("l1") or {}
    rt = res.get("routes") or {}
    png = res.get("ping") or {}
    wan = res.get("wan") or {}
    iface = (res.get("iface") or {}).get("wired")
    win_h = res.get("window_hours", 24)

    if res.get("error"):
        chk("probe", "FAIL", res["error"])
    elif (res.get("iface") or {}).get("error"):
        chk("iface", "FAIL", res["iface"]["error"])
    elif not iface:
        chk("iface", "FAIL", "no wired NIC with carrier — nothing to bench")
    else:
        # L1 ---------------------------------------------------------------
        carrier = l1.get("carrier")
        chk("l1.carrier",
            "PASS" if carrier else ("WARN" if carrier is None else "FAIL"),
            "carrier=%s" % carrier)

        speed = l1.get("speed_mbps")
        p1g = l1.get("partner_1g")
        duplex = l1.get("duplex")
        if speed is None:
            chk("l1.speed", "WARN",
                "speed unknown — %s"
                % (l1.get("ethtool", {}).get("error")
                   or "ethtool unavailable"))
        elif speed >= 1000:
            chk("l1.speed", "PASS",
                "%d Mb/s %s (partner 1G=%s)" % (speed, duplex, p1g))
        elif speed >= 100:
            chk("l1.speed", "WARN",
                "%d Mb/s %s — below gigabit%s" % (
                    speed, duplex,
                    " though partner advertises 1G" if p1g else
                    " (partner max %s)" % l1.get("partner_max_mbps")))
        else:
            chk("l1.speed", "FAIL", "%d Mb/s — far below expected" % speed)

        if duplex and str(duplex).lower().startswith("half"):
            chk("l1.duplex", "WARN", "half-duplex link")

        flaps = l1.get("flaps")
        if flaps is None:
            chk("l1.flaps", "PASS",
                "kernel log unreadable — flap count n/a "
                "(%s)" % (l1.get("note") or ""))
        elif flaps == 0:
            chk("l1.flaps", "PASS",
                "no link up/down events in %.0fh" % win_h)
        elif flaps <= 20:
            chk("l1.flaps", "WARN",
                "%d link events in %.0fh window" % (flaps, win_h))
        else:
            chk("l1.flaps", "FAIL",
                "%d link events in %.0fh — unstable link" % (flaps, win_h))

        delta = l1.get("errors_delta") or {}
        grew = {k: v for k, v in delta.items()
                if isinstance(v, (int, float)) and v > 0}
        if not grew:
            chk("l1.errors", "PASS", "no counter growth under load")
        else:
            chk("l1.errors", "WARN",
                "grew: " + ", ".join("%s+%d" % (k, v)
                                     for k, v in sorted(grew.items())))

        # routing -----------------------------------------------------------
        wifi = (res.get("iface") or {}).get("wifi") or []
        w4 = rt.get("wired_wins_v4")
        if w4 is True:
            chk("route.v4", "PASS",
                "v4 default via %s dev %s"
                % ((rt.get("v4") or {}).get("via"), iface))
        elif w4 is False:
            chk("route.v4", "FAIL",
                "v4 route get -> dev %s (wifi=%s) — wired lost"
                % ((rt.get("v4") or {}).get("dev"), ",".join(wifi)))
        else:
            chk("route.v4", "WARN",
                "no v4 default route: %s"
                % ((rt.get("v4") or {}).get("raw") or "unreachable"))

        w6 = rt.get("wired_wins_v6")
        if w6 is True:
            chk("route.v6", "PASS", "v6 route via %s" % iface)
        elif w6 is False:
            chk("route.v6", "FAIL",
                "v6 route get -> dev %s — wired lost v6"
                % ((rt.get("v6") or {}).get("dev")))
        else:
            chk("route.v6", "WARN",
                "IPv6 unreachable/disabled — %s"
                % (((rt.get("v6") or {}).get("raw") or "")[:80]
                   or "no route"))

        gw = rt.get("gateway")
        home = rt.get("gateway_in_home")
        if not gw:
            chk("route.gateway", "FAIL", "no IPv4 default gateway")
        elif home is False:
            chk("route.gateway", "WARN",
                "gateway %s outside home net — off-net or wrong subnet"
                % gw)
        else:
            chk("route.gateway", "PASS", "gateway %s in home net" % gw)

        arp = rt.get("arp")
        if arp and arp.get("lladdr"):
            chk("route.arp", "PASS",
                "%s -> %s (%s)" % (gw, arp["lladdr"], arp.get("state")))
        elif gw and home is not False:
            chk("route.arp", "WARN",
                "no ARP/ND entry for gateway %s" % gw)

        # latency -------------------------------------------------------------
        for key, label in (("gateway", "ping.gw"), ("peer", "ping.peer")):
            p = png.get(key)
            if not p or png.get("skipped"):
                continue
            if p.get("error"):
                chk(label, "WARN" if key == "peer" else "FAIL",
                    "%s unreachable: %s"
                    % (p.get("target"), p["error"]))
                continue
            loss = p.get("loss_pct", 100)
            avg = p.get("rtt_avg")
            if loss >= 100:
                chk(label, "WARN" if key == "peer" else "FAIL",
                    "%s 100%% loss" % p.get("target"))
            elif loss > 0:
                chk(label, "WARN",
                    "%s loss=%.0f%% avg=%sms"
                    % (p.get("target"), loss, avg))
            elif avg is not None and avg > (20 if key == "gateway" else 80):
                chk(label, "WARN",
                    "%s avg rtt %.1fms high for wired LAN"
                    % (p.get("target"), avg))
            else:
                chk(label, "PASS",
                    "%s avg=%.2fms max=%.2fms loss=0%%"
                    % (p.get("target"), avg if avg is not None else -1,
                       p.get("rtt_max") if p.get("rtt_max") is not None
                       else -1))

        # wan -------------------------------------------------------------------
        if not wan.get("skipped"):
            dl, ul = wan.get("dl_avg"), wan.get("ul_avg")
            if dl is None and ul is None:
                chk("wan", "WARN",
                    "cloudflare test failed: %s"
                    % "; ".join((wan.get("errors") or ["no data"])[:2]))
            else:
                detail = "DL avg %s Mbps (%s) / UL avg %s Mbps (%s)" % (
                    dl,
                    "/".join("%.0f" % v for v in wan.get("dl_mbps", [])
                             if v is not None) or "-",
                    ul,
                    "/".join("%.0f" % v for v in wan.get("ul_mbps", [])
                             if v is not None) or "-")
                vals = [v for v in (dl, ul) if v is not None]
                worst = min(vals) if vals else 0
                chk("wan", "PASS" if worst >= 50 else "WARN",
                    detail + (" — low throughput" if worst < 50 else ""))

    res["checks"] = checks
    res["verdict"] = max((c["verdict"] for c in checks),
                         key=lambda v: SEV[v], default="PASS")
    return res


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def fmt_num(v, nd=1):
    return "-" if v is None else ("%.*f" % (nd, v))


def _carrier_str(v):
    return "up" if v else ("down" if v is False else "?")


def render_table(res: dict) -> str:
    L = []
    a = L.append
    tgt = res.get("target", "local")
    a("net-cable-bench  target=%s  mode=%s  at=%s"
      % (tgt, res.get("mode"), res.get("at")))
    iface = res.get("iface") or {}
    a("iface: wired=%s wifi=%s"
      % (iface.get("wired"),
         ",".join(iface.get("wifi") or []) or "none"))
    a("")
    _l1err = (res.get("l1") or {}).get("error")
    if res.get("error") or iface.get("error") or _l1err:
        a("ERROR: %s" % (res.get("error") or iface.get("error")
                         or _l1err))
        a("VERDICT: %s" % res.get("verdict", "FAIL"))
        return "\n".join(L)
    l1 = res.get("l1") or {}
    rt = res.get("routes") or {}
    png = res.get("ping") or {}
    wn = res.get("wan") or {}

    a("L1 LINK HEALTH (%s)" % (l1.get("iface") or iface.get("wired") or "?"))
    a("  carrier            %s" % _carrier_str(l1.get("carrier")))
    a("  speed/duplex       %s Mb/s %s" % (
        fmt_num(l1.get("speed_mbps"), 0), l1.get("duplex") or "?"))
    pm = l1.get("partner_modes") or []
    a("  partner advertises %s" % (", ".join(pm) if pm else "n/a"))
    a("  kernel link events %s in %.0fh (src=%s)" % (
        l1.get("flaps"), res.get("window_hours", 24),
        l1.get("source") or "n/a"))
    if l1.get("up_speeds"):
        a("  up-speeds seen    %s Mb/s" % ", ".join(
            str(s) for s in l1["up_speeds"]))
    d = l1.get("errors_delta") or {}
    a("  error deltas       " + (", ".join(
        "%s=%+d" % (k, v) for k, v in d.items() if v is not None)
        or "n/a"))
    a("")
    a("ROUTING GUARD")
    v4, v6 = rt.get("v4") or {}, rt.get("v6") or {}
    a("  v4 route get       %s" % (v4.get("raw") or "n/a"))
    a("  v6 route get       %s" % ((v6.get("raw") or "n/a")[:100]))
    a("  gateway            %s home=%s" % (rt.get("gateway"),
                                        rt.get("gateway_in_home")))
    arp = rt.get("arp") or {}
    a("  gateway ARP        %s %s %s" % (
        rt.get("gateway"), arp.get("lladdr") or "-",
        arp.get("state") or "-"))
    r4 = "; ".join("via %s dev %s m%s" % (r.get("via"), r.get("dev"),
                                        r.get("metric"))
                   for r in rt.get("defaults_v4", [])) or "none"
    r6 = "; ".join("via %s dev %s m%s" % (r.get("via"), r.get("dev"),
                                        r.get("metric"))
                   for r in rt.get("defaults_v6", [])) or "none"
    a("  default routes v4  %s" % r4)
    a("  default routes v6  %s" % r6)
    a("")
    a("LATENCY (wired-bound ping, n=%s)" % png.get("count", "-"))
    if png.get("skipped"):
        a("  skipped (%s)" % png["skipped"])
    for key in ("gateway", "peer"):
        p = png.get(key)
        if not p:
            continue
        if p.get("error"):
            a("  %-17s %s ERROR %s" % (key, p.get("target"), p["error"]))
        else:
            a("  %-17s %-15s loss=%-4s rtt min/avg/max/mdev = "
              "%.2f/%.2f/%.2f/%.2f ms" % (
                  key, p.get("target"),
                  "%.0f%%" % p.get("loss_pct", -1),
                  p.get("rtt_min") or -1, p.get("rtt_avg") or -1,
                  p.get("rtt_max") or -1, p.get("rtt_mdev") or -1))
    a("")
    a("WAN THROUGHPUT (cloudflare)")
    if wn.get("skipped"):
        a("  skipped (mode=%s)" % res.get("mode"))
    else:
        a("  DL x%s  %s Mb/s   avg=%s" % (
            wn.get("dl_reps"),
            "/".join(fmt_num(v, 0) for v in wn.get("dl_mbps", [])),
            fmt_num(wn.get("dl_avg"), 1)))
        a("  UL x%s  %s Mb/s   avg=%s" % (
            wn.get("ul_reps"),
            "/".join(fmt_num(v, 0) for v in wn.get("ul_mbps", [])),
            fmt_num(wn.get("ul_avg"), 1)))
        if wn.get("bound_src"):
            a("  bound to src %s (wired iface addr)" % wn["bound_src"])
        for e in (wn.get("errors") or [])[:3]:
            a("  error: %s" % e)
    a("")
    a("CHECKS")
    for c in res.get("checks", []):
        a("  %-5s %-14s %s" % (c["verdict"], c["name"], c["detail"]))
    a("")
    a("VERDICT: %s" % res.get("verdict", "?"))
    return "\n".join(L)


# ---------------------------------------------------------------------------
# Baseline / compare
# ---------------------------------------------------------------------------
def save_baseline(res: dict, tag: str, directory: str) -> str:
    tgt = (res.get("target") or "local").replace("/", "_")
    host = ((res.get("iface") or {}).get("wired")
            or res.get("hostname") or "host")
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", tag)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "baseline-%s-%s-%s.json"
                        % (tgt, host, safe))
    doc = dict(res)
    doc["baseline"] = {"tag": tag,
                       "saved_at": datetime.now(timezone.utc).isoformat()}
    with open(path, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")
    return path


def metric_of(res: dict, key: str):
    l1 = res.get("l1") or {}
    rt = res.get("routes") or {}
    png = res.get("ping") or {}
    wn = res.get("wan") or {}
    gw = png.get("gateway") or {}
    peer = png.get("peer") or {}
    err_growth = sum(v for v in (l1.get("errors_delta") or {}).values()
                     if isinstance(v, (int, float)) and v > 0)
    table = {
        "speed_mbps": l1.get("speed_mbps"),
        "duplex": l1.get("duplex"),
        "partner_1g": l1.get("partner_1g"),
        "flaps": l1.get("flaps"),
        "err_growth": err_growth,
        "wired_wins_v4": rt.get("wired_wins_v4"),
        "wired_wins_v6": rt.get("wired_wins_v6"),
        "gw_in_home": rt.get("gateway_in_home"),
        "gw_rtt_avg": gw.get("rtt_avg"),
        "peer_rtt_avg": peer.get("rtt_avg"),
        "gw_loss": gw.get("loss_pct"),
        "peer_loss": peer.get("loss_pct"),
        "dl_avg": wn.get("dl_avg"),
        "ul_avg": wn.get("ul_avg"),
    }
    return table.get(key)


# (key, label, better-direction) — lower/higher/eq
COMPARE_METRICS = [
    ("speed_mbps", "L1 speed (Mb/s)", "higher"),
    ("duplex", "L1 duplex", "eq"),
    ("partner_1g", "partner advertises 1G", "eq"),
    ("flaps", "kernel link events", "lower"),
    ("err_growth", "error-counter growth", "lower"),
    ("wired_wins_v4", "wired wins v4 route", "eq"),
    ("wired_wins_v6", "wired wins v6 route", "eq"),
    ("gw_in_home", "gateway in home net", "eq"),
    ("gw_rtt_avg", "gw rtt avg (ms)", "lower"),
    ("peer_rtt_avg", "peer rtt avg (ms)", "lower"),
    ("gw_loss", "gw loss %", "lower"),
    ("peer_loss", "peer loss %", "lower"),
    ("dl_avg", "WAN DL avg (Mb/s)", "higher"),
    ("ul_avg", "WAN UL avg (Mb/s)", "higher"),
]


def compare_verdict(key, before, after):
    if before is None and after is None:
        return "PASS", "n/a both"
    if before is None:
        return "WARN", "no baseline value"
    if after is None:
        return "WARN", "no current value"
    if isinstance(before, bool) or isinstance(after, bool):
        return ("PASS" if before == after else "FAIL",
                "%s -> %s" % (before, after))
    if isinstance(before, str) or isinstance(after, str):
        return ("PASS" if before == after else "WARN",
                "%s -> %s" % (before, after))
    try:
        b, a = float(before), float(after)
    except (TypeError, ValueError):
        return "PASS", "%s -> %s" % (before, after)
    direction = next(d for k, _l, d in COMPARE_METRICS if k == key)
    if direction == "eq":
        return ("PASS" if a == b else "FAIL", "%s -> %s" % (b, a))
    if b == 0:
        if a == 0:
            return "PASS", "0 -> 0"
        return ("WARN" if direction == "lower" else "PASS",
                "%s -> %s" % (b, a))
    delta = (a - b) / abs(b)
    if direction == "lower":
        if delta <= 0:
            return "PASS", "%s -> %s (improved)" % (b, a)
        if delta <= 0.5:
            return "WARN", "%s -> %s (+%.0f%%)" % (b, a, delta * 100)
        return "FAIL", "%s -> %s (+%.0f%%)" % (b, a, delta * 100)
    if delta >= 0:
        return "PASS", "%s -> %s" % (b, a)
    if delta >= -0.3:
        return "WARN", "%s -> %s (%.0f%%)" % (b, a, delta * 100)
    return "FAIL", "%s -> %s (%.0f%%)" % (b, a, delta * 100)


def _fmt_metric(v):
    if v is None:
        return "-"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return "%.2f" % v
    return str(v)


def render_compare(before: dict, after: dict) -> str:
    L = []
    a = L.append
    meta = before.get("baseline") or {}
    a("net-cable-bench COMPARE")
    a("  baseline : target=%s tag=%s saved=%s" % (
        before.get("target"), meta.get("tag"), meta.get("saved_at")))
    a("  current  : target=%s mode=%s at=%s" % (
        after.get("target"), after.get("mode"), after.get("at")))
    a("")
    a("%-24s %14s %14s %8s  %s"
      % ("metric", "before", "after", "verdict", "note"))
    worst = "PASS"
    for key, label, _dir in COMPARE_METRICS:
        b = metric_of(before, key)
        c = metric_of(after, key)
        v, note = compare_verdict(key, b, c)
        if SEV[v] > SEV[worst]:
            worst = v
        a("%-24s %14s %14s %8s  %s"
          % (label, _fmt_metric(b), _fmt_metric(c), v, note))
    a("")
    a("overall compare verdict: %s" % worst)
    a("current bench verdict   : %s" % after.get("verdict", "?"))
    return "\n".join(L)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Fleet cable & bandwidth benchmark "
                    "(L1/ethtool + route guard + ping + WAN).")
    ap.add_argument("--host", default=None,
                    help="ssh alias to probe remotely "
                         "(default: run locally)")
    ap.add_argument("--iface", default=None,
                    help="interface to bench (default: auto-pick wired "
                         "with carrier)")
    ap.add_argument("--mode", choices=["l1", "lan", "wan", "all"],
                    default="lan",
                    help="l1=health+routes only, lan=+pings (default), "
                         "wan=+cloudflare throughput, all=wan")
    ap.add_argument("--count", type=int, default=20,
                    help="ping packet count per target (default 20)")
    ap.add_argument("--peer", default=None,
                    help="LAN peer IP for the second ping "
                         "(default 192.168.2.200 AP anchor; '' disables)")
    ap.add_argument("--gateway", default=None,
                    help="override gateway IP (default: from default "
                         "route)")
    ap.add_argument("--home-cidr", default="192.168.2.0/24",
                    help="home LAN cidr for the gateway check")
    ap.add_argument("--window-hours", type=float, default=24,
                    help="kernel-log window for flap counting")
    ap.add_argument("--wan-bytes", type=int, default=50 * 1024 * 1024,
                    help="cloudflare test object size (default 50MB)")
    ap.add_argument("--wan-dl", type=int, default=3)
    ap.add_argument("--wan-ul", type=int, default=2)
    ap.add_argument("--json", action="store_true",
                    help="emit the full result JSON on stdout")
    ap.add_argument("--out", default=None,
                    help="also write result JSON to this path")
    ap.add_argument("--save-baseline", metavar="TAG", default=None,
                    help="store the result as a named baseline")
    ap.add_argument("--baseline-dir", default=DEFAULT_BASELINE_DIR,
                    help="baseline directory "
                         "(default reports/net-cable-bench/)")
    ap.add_argument("--compare", metavar="FILE", default=None,
                    help="compare a fresh run against a saved baseline "
                         "JSON")
    ap.add_argument("--quiet", action="store_true",
                    help="suppress the table (use with --json/--out)")
    a = ap.parse_args()

    cfg = {
        "mode": a.mode,
        "count": a.count,
        "iface": a.iface,
        "peer": a.peer if a.peer is not None else "192.168.2.200",
        "home_cidr": a.home_cidr,
        "window_hours": a.window_hours,
        "wan_bytes": a.wan_bytes,
        "wan_dl": a.wan_dl,
        "wan_ul": a.wan_ul,
    }
    if a.gateway:
        cfg["gateway_override"] = a.gateway

    res = evaluate(run_probe(a.host, cfg, probe_timeout(cfg)))

    if a.out:
        try:
            with open(a.out, "w") as f:
                json.dump(res, f, indent=1, sort_keys=True)
                f.write("\n")
        except OSError as e:
            sys.stderr.write("net-cable-bench: --out failed: %s\n" % e)

    if a.save_baseline:
        path = save_baseline(res, a.save_baseline, a.baseline_dir)
        sys.stderr.write("baseline saved: %s\n" % path)

    if a.compare:
        try:
            with open(a.compare) as f:
                before = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            sys.stderr.write("net-cable-bench: cannot read baseline: %s\n"
                             % e)
            return 2
        print(render_compare(before, res))
        return 0

    if a.json:
        print(json.dumps(res, indent=1, sort_keys=True))
    elif not a.quiet:
        print(render_table(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
