#!/usr/bin/env python3
"""llm-admission-shim — per-upstream load-gated proxy for local ollama legs.

LiteLLM's local ollama legs are static api_base entries: when a host
saturates (omen hit load ~67/12 cores during a TEI bench on 2026-12-07)
nothing sheds load and chains keep queueing slow calls. This shim binds
ONE listener per declared upstream (SSOT: docs/ssot/infrastructure/
ssot.llm-admission.yml) and gates every request on that upstream's host
signals — a denied leg gets an instant 503 so LiteLLM falls back to the
next chain entry, the same contract kkmac-admission-shim :11447 proves.

Unlike embed-pool-shim (which races a pool for /api/embed), this shim is
1:1 per leg — LiteLLM keeps per-upstream placement (qwen2.5:7b lives on
tony-dell, gemma3:12b on colab, etc.) and each leg fails independently.

Config (env):
  LLM_ADM_UPSTREAMS         JSON array rendered from ssot.llm-admission.yml:
      [{"name":"tonydell","listen":"100.102.134.91:11451",
        "upstream":"http://100.68.142.13:11446","probe":"ssh:tony-dell",
        "max_load_per_core":1.5,"min_mem_avail_mb":1024,
        "min_disk_free_gb":5,"max_resident_models":3,"max_temp_c":null,
        "enabled":true,"deny_file":"/run/user/1001/x.deny"}, ...]
      probe: "local" | "ssh:<host>" | "http:<url>" | "none"
  LLM_ADM_CACHE_S           gate snapshot TTL per upstream (default 5)
  LLM_ADM_PROBE_TIMEOUT_S   ssh/http//api/ps probe budget (default 4)
  LLM_ADM_UPSTREAM_TIMEOUT_S upstream call timeout (default 130 — above
                            LiteLLM's 120s leg timeout so semantics stay
                            the caller's, not the shim's)

Gate signals per upstream (all cached CACHE_S seconds):
  - host probe (local /proc, ssh sh -s key=value, or http JSON):
    load1, cores, mem_avail_mb, disk_free_gb, temp_c (max thermal zone,
    where readable)
  - ollama GET {upstream}/api/ps — doubles as upstream_ok reachability
    check and resident-model count

Deny reasons (503, fail closed):
  force_deny, probe_failed, upstream_unreachable, load_high, mem_low,
  disk_low, temp_high, temp_unknown, too_many_resident_models

Endpoints:
  GET /health, /healthz  per-upstream gate snapshot + counters (never gated)
  * anything else        gated transparent proxy to that listener's upstream
                         (covers OpenAI /v1/* AND ollama native /api/*)
"""
import http.client
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CACHE_S = float(os.environ.get("LLM_ADM_CACHE_S", "5"))
PROBE_TIMEOUT = float(os.environ.get("LLM_ADM_PROBE_TIMEOUT_S", "4"))
UPSTREAM_TIMEOUT = float(os.environ.get("LLM_ADM_UPSTREAM_TIMEOUT_S", "130"))
STATE_DIR = os.environ.get(
    "LLM_ADM_STATE_DIR",
    os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"),
                 "llm-admission-shim"))

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate",
              "proxy-authorization", "te", "trailer", "trailers",
              "transfer-encoding", "upgrade", "host", "content-length"}
RESP_STRIP = HOP_BY_HOP - {"content-length"}

# Read-only host probe shipped over `ssh <host> sh -s` stdin — POSIX sh +
# coreutils only, emits key=value so the parser never sees quoting issues.
SSH_PROBE_SH = r"""
load1=$(awk '{print $1}' /proc/loadavg 2>/dev/null)
cores=$(nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo 2>/dev/null)
mem_kb=$(awk '/MemAvailable/{print $2}' /proc/meminfo 2>/dev/null)
disk_kb=$(df -Pk / 2>/dev/null | awk 'NR==2{print $4}')
temp_mc=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
printf 'load1=%s\ncores=%s\nmem_avail_mb=%s\ndisk_free_gb=%s\ntemp_mc=%s\n' \
  "$load1" "$cores" "$((mem_kb/1024))" "$((disk_kb/1024/1024))" "$temp_mc"
"""


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_kv(text):
    out = {}
    for line in text.splitlines():
        k, _, v = line.partition("=")
        if k and v != "":
            out[k.strip()] = v.strip()
    return out


def _local_signals():
    s = {"source": "local"}
    try:
        s["load1"] = float(open("/proc/loadavg").read().split()[0])
    except Exception:
        pass
    try:
        s["cores"] = float(os.cpu_count() or 0)
    except Exception:
        pass
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                s["mem_avail_mb"] = int(line.split()[1]) // 1024
                break
    except Exception:
        pass
    try:
        st = os.statvfs("/")
        s["disk_free_gb"] = round(
            st.f_bavail * st.f_frsize / (1024 ** 3), 1)
    except Exception:
        pass
    temps = []
    tdir = "/sys/class/thermal"
    if os.path.isdir(tdir):
        for z in os.listdir(tdir):
            if not z.startswith("thermal_zone"):
                continue
            try:
                with open(os.path.join(tdir, z, "temp")) as f:
                    temps.append(float(f.read().strip()) / 1000.0)
            except Exception:
                continue
    if temps:
        s["temp_c"] = round(max(temps), 1)
    return s


def _ssh_signals(host):
    r = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
         host, "sh", "-s"],
        input=SSH_PROBE_SH, capture_output=True, text=True,
        timeout=PROBE_TIMEOUT + 4)
    if r.returncode != 0:
        raise RuntimeError(f"ssh probe rc={r.returncode}: "
                           f"{r.stderr.strip()[:120]}")
    kv = _parse_kv(r.stdout)
    s = {"source": f"ssh:{host}"}
    for k in ("load1", "cores"):
        v = _f(kv.get(k))
        if v is not None:
            s[k] = v
    for k in ("mem_avail_mb", "disk_free_gb"):
        v = _f(kv.get(k))
        if v is not None:
            s[k] = v
    temp_mc = _f(kv.get("temp_mc"))
    if temp_mc is not None and 0 < temp_mc < 150000:
        s["temp_c"] = round(temp_mc / 1000.0, 1)
    return s


def _http_signals(url):
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as r:
        doc = json.loads(r.read().decode())
    if not isinstance(doc, dict):
        raise ValueError("http probe: non-object JSON")
    s = {"source": f"http:{url}"}
    aliases = {"cores": ("cores", "cpu_count"),
               "mem_avail_mb": ("mem_avail_mb", "mem_available_mb"),
               "disk_free_gb": ("disk_free_gb", "disk_free")}
    for k, keys in aliases.items():
        for key in keys:
            v = _f(doc.get(key))
            if v is not None:
                s[k] = v
                break
    for k in ("load1", "temp_c"):
        v = _f(doc.get(k))
        if v is not None:
            s[k] = v
    return s


def _ollama_ps(upstream):
    """GET {upstream}/api/ps -> (ok, resident_model_count|None)."""
    u = urllib.parse.urlsplit(upstream)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80,
                                      timeout=PROBE_TIMEOUT)
    try:
        conn.request("GET", "/api/ps")
        r = conn.getresponse()
        data = r.read()
        if r.status != 200:
            return False, None
        try:
            models = json.loads(data).get("models") or []
            return True, len(models)
        except Exception:
            return True, None
    except Exception:
        return False, None
    finally:
        conn.close()


def _gate(cfg):
    """Evaluate one upstream's admission gates. Cached CACHE_S seconds;
    a cache-miss pays one probe round (ssh ~0.3s) — steady-state eval is
    microseconds so the 503 path stays far under the 100ms budget."""
    name = cfg["name"]
    with _reg_lock:
        st = _reg[name]["gate"]
        if st["at"] and time.time() - st["at"] < CACHE_S:
            return st["snap"]
    reasons = []
    signals = {}
    probe = cfg.get("probe") or "none"
    if probe == "local":
        try:
            signals = _local_signals()
        except Exception as exc:
            reasons.append(f"probe_failed:{type(exc).__name__}")
    elif probe.startswith("ssh:"):
        try:
            signals = _ssh_signals(probe[4:])
        except Exception as exc:
            reasons.append(f"probe_failed:{type(exc).__name__}")
    elif probe.startswith("http:"):
        try:
            signals = _http_signals(probe[5:])
        except Exception as exc:
            reasons.append(f"probe_failed:{type(exc).__name__}")
    # host-signal gates — skipped entirely when the probe already failed
    # or was not configured (probe: none = reachability-only upstream)
    if not reasons and probe != "none":
        load1 = _f(signals.get("load1"))
        cores = _f(signals.get("cores"))
        ceiling = _f(cfg.get("max_load_per_core"))
        if load1 is not None and cores and cores > 0 and ceiling:
            per_core = load1 / cores
            signals["load_per_core"] = round(per_core, 2)
            signals["load_limit_per_core"] = ceiling
            if per_core > ceiling:
                reasons.append("load_high")
        elif ceiling:
            reasons.append("load_unknown")
        mem = _f(signals.get("mem_avail_mb"))
        floor = _f(cfg.get("min_mem_avail_mb"))
        if floor:
            if mem is None:
                reasons.append("mem_unknown")
            elif mem < floor:
                reasons.append("mem_low")
        disk = _f(signals.get("disk_free_gb"))
        dfloor = _f(cfg.get("min_disk_free_gb"))
        if dfloor:
            if disk is None:
                reasons.append("disk_unknown")
            elif disk < dfloor:
                reasons.append("disk_low")
        temp = _f(signals.get("temp_c"))
        tmax = _f(cfg.get("max_temp_c"))
        if tmax:
            if temp is None:
                reasons.append("temp_unknown")
            elif temp > tmax:
                reasons.append("temp_high")
    # drain switch — per-upstream deny file, checked every call (cheap)
    deny = cfg.get("deny_file")
    if deny and os.path.exists(deny):
        reasons.insert(0, "force_deny")
    # upstream reachability + resident-model count — only probed when the
    # host gates already pass, so the deny path never pays for it
    upstream_ok = None
    resident = None
    if not reasons:
        upstream_ok, resident = _ollama_ps(cfg["upstream"])
        if not upstream_ok:
            reasons.append("upstream_unreachable")
        else:
            rmax = cfg.get("max_resident_models")
            if rmax is not None and resident is not None \
                    and resident > int(rmax):
                reasons.append("too_many_resident_models")
    snap = {"eligible": not reasons, "reasons": reasons,
            "signals": signals, "upstream_ok": upstream_ok,
            "resident_models": resident, "at": time.time()}
    with _reg_lock:
        _reg[name]["gate"].update(at=snap["at"], snap=snap)
    return snap


def _deny_file_default(name):
    return os.path.join(STATE_DIR, f"{name}.deny")


def _load_upstreams():
    raw = os.environ.get("LLM_ADM_UPSTREAMS", "").strip()
    if not raw:
        raise SystemExit("LLM_ADM_UPSTREAMS is empty — render it from "
                         "docs/ssot/infrastructure/ssot.llm-admission.yml")
    doc = json.loads(raw)
    if isinstance(doc, dict):
        doc = doc.get("upstreams") or doc.get("hosts")
    if not isinstance(doc, list):
        raise SystemExit("LLM_ADM_UPSTREAMS must be a JSON array")
    out = []
    for i, u in enumerate(doc):
        if not isinstance(u, dict):
            raise SystemExit(f"LLM_ADM_UPSTREAMS[{i}] not an object")
        if u.get("enabled") is False:
            continue
        for f in ("name", "listen", "upstream"):
            if not u.get(f):
                raise SystemExit(f"LLM_ADM_UPSTREAMS[{i}] missing {f}")
        u = dict(u)
        u["deny_file"] = u.get("deny_file") or _deny_file_default(u["name"])
        u["upstream"] = u["upstream"].rstrip("/")
        out.append(u)
    if not out:
        raise SystemExit("LLM_ADM_UPSTREAMS has no enabled upstreams")
    names = [u["name"] for u in out]
    if len(names) != len(set(names)):
        raise SystemExit("LLM_ADM_UPSTREAMS duplicate names")
    return out


_reg = {}          # name -> {cfg, gate:{at,snap}, stats:{...}}
_reg_lock = threading.Lock()


def _upstream_conn(upstream):
    u = urllib.parse.urlsplit(upstream)
    return http.client.HTTPConnection(u.hostname, u.port or 80,
                                      timeout=UPSTREAM_TIMEOUT)


class ShimHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "llm-admission-shim/1.0"
    UPSTREAM = None          # set per-listener subclass

    def _reply(self, status, obj, extra_headers=None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _health(self):
        # Refresh stale gate snapshots so a scrape always shows current
        # state — an idle leg must not display a stale admit forever.
        # _gate() is cache-cheap when fresh; stale entries pay one probe
        # round (bounded by PROBE_TIMEOUT).
        for cfg in (ent["cfg"] for ent in _reg.values()):
            _gate(cfg)
        now = time.time()
        ups = {}
        for name, ent in _reg.items():
            cfg = ent["cfg"]
            with _reg_lock:
                snap = dict(ent["gate"]["snap"] or {})
                stats = dict(ent["stats"])
            snap["fresh"] = bool(snap.get("at")) \
                and now - snap["at"] < CACHE_S
            ups[name] = {
                "listen": cfg["listen"], "upstream": cfg["upstream"],
                "probe": cfg.get("probe") or "none",
                "eligible": snap.get("eligible"),
                "reasons": snap.get("reasons") or [],
                "signals": snap.get("signals") or {},
                "upstream_ok": snap.get("upstream_ok"),
                "resident_models": snap.get("resident_models"),
                "gate_age_s": (round(now - snap["at"], 1)
                               if snap.get("at") else None),
                "stats": stats,
            }
        self._reply(200, {"ok": True, "shim": "llm-admission-shim",
                          "cache_s": CACHE_S, "upstreams": ups})

    def _proxy(self):
        cfg = self.UPSTREAM
        name = cfg["name"]
        if self.path in ("/health", "/healthz"):
            self._health()
            return
        snap = _gate(cfg)
        with _reg_lock:
            _reg[name]["stats"]["admitted" if snap["eligible"]
                                 else "denied"] += 1
        if not snap["eligible"]:
            # drain the unread request body so keep-alive doesn't parse it
            # as a new request line, then close — denial is terminal.
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(min(length, 1 << 24))
            self.close_connection = True
            self._reply(503, {"error": {
                "message": "llm-admission denied (%s): %s"
                           % (name, "+".join(snap["reasons"] or ["unknown"])),
                "type": "admission_denied",
                "code": "llm_admission_denied",
                "reasons": snap["reasons"],
                "upstream": name,
                "signals": snap.get("signals") or {},
            }})
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in HOP_BY_HOP}
        try:
            conn = _upstream_conn(cfg["upstream"])
            conn.request(self.command, self.path, body=body,
                         headers=headers)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as exc:
            with _reg_lock:
                _reg[name]["stats"]["upstream_errors"] += 1
            self._reply(502, {"error": {
                "message": "llm-admission upstream %s unreachable: %s"
                           % (name, exc),
                "type": "upstream_error",
                "code": "llm_admission_upstream_down",
                "upstream": name}})
            return
        with _reg_lock:
            _reg[name]["stats"]["proxied"] += 1
        resp_headers = [(k, v) for k, v in resp.getheaders()
                        if k.lower() not in RESP_STRIP]
        has_len = resp.getheader("Content-Length") is not None
        self.send_response(resp.status)
        for k, v in resp_headers:
            self.send_header(k, v)
        self.send_header("x-llm-admission-upstream", name)
        if not has_len:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        try:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _proxy

    def log_message(self, fmt, *args):
        sys.stderr.write("llm-adm %s - %s\n"
                         % (self.address_string(), fmt % args))


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    upstreams = _load_upstreams()
    for u in upstreams:
        _reg[u["name"]] = {
            "cfg": u,
            "gate": {"at": 0.0, "snap": None},
            "stats": {"admitted": 0, "denied": 0, "proxied": 0,
                      "upstream_errors": 0, "started": time.time()},
        }
    servers = []
    for u in upstreams:
        host, _, port = u["listen"].rpartition(":")
        handler = type("ShimHandler_" + u["name"].replace("-", "_"),
                       (ShimHandler,), {"UPSTREAM": u})
        try:
            srv = ThreadingHTTPServer((host or "127.0.0.1", int(port)),
                                      handler)
        except OSError as exc:
            raise SystemExit(f"cannot bind {u['listen']} for "
                             f"{u['name']}: {exc}")
        servers.append(srv)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        print(f"llm-admission-shim {u['name']}: {u['listen']} -> "
              f"{u['upstream']} (probe={u.get('probe') or 'none'})",
              file=sys.stderr, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
