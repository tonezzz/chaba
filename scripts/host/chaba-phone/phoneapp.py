#!/data/data/com.termux/files/usr/bin/python3
"""Phone app server: static files + kanban UI + board-api proxy."""
import json, os, base64, re, time, urllib.request, urllib.error, subprocess, shutil
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

HOME = os.path.expanduser("~")
BASE = "https://idc03.taila0626a.ts.net:10000"
PORT = 8000
ICON_192 = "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"
ICON_512 = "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"
MANIFEST = json.dumps({
  "name": "Chaba PWA", "short_name": "Chaba",
  "start_url": "/kanban", "scope": "/", "display": "standalone",
  "background_color": "#00080c", "theme_color": "#00080c",
  "icons": [
    {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}
  ]
})

WHISPER = "http://100.72.146.39:8914/v1/audio/transcriptions"
WHISPER_MODEL = "qwen3-asr"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
GEMINI_KEY = ""
try:
    for _l in open(os.path.expanduser("~/gemini.env")):
        if _l.startswith("GEMINI_API_KEY="):
            GEMINI_KEY = _l.split("=", 1)[1].strip()
except Exception:
    pass

VIZ_API = "https://tony-dell.taila0626a.ts.net/api/input-bridge/viz"
VIZ_NOW = "https://tony-dell.taila0626a.ts.net/api/input-bridge/viz-now"
VIZ_WEB = "https://tony-dell.taila0626a.ts.net"
VIZ_CACHE = os.path.expanduser("~/viz-cache")
IB_BASE = "https://tony-dell.taila0626a.ts.net/api/input-bridge"
SELF_EDGE = "https://tony-dell.taila0626a.ts.net/apps/phoneapp"
MPV = shutil.which("mpv") or "/data/data/com.termux/files/usr/bin/mpv"

# KK music composer — ACE-Step 1.5 REST API on kk-mac (tailnet).
# Service: ai.chaba.acestep-api LaunchAgent (scripts/host/kk-mac/).
# Card: kk-music-composer-ai-icon-on-chaba-phone-c7588b (OPS-2651).
KK_API = "http://100.108.217.17:8001"
KK_API_KEY = ""
try:
    for _l in open(os.path.expanduser("~/acestep.env")):
        if _l.startswith("ACESTEP_API_KEY="):
            KK_API_KEY = _l.split("=", 1)[1].strip()
except Exception:
    pass
COMPOSE_DIR = os.path.expanduser("~/compose")
COMPOSE_PROV = os.path.join(COMPOSE_DIR, "provenance.jsonl")
COMPOSE_PROJ = os.path.join(COMPOSE_DIR, "projects.json")
COMPOSE_PENDING = os.path.join(COMPOSE_DIR, "pending")
COMPOSE_VO = os.path.join(COMPOSE_DIR, "voiceovers")

# Phone-screen -> Chromecast cast lane (card phone-screen-to-tv-hls-cast).
# cast-hls.sh + hls-serve.py are svc.sh leaves gated by ~/cast-hls.on —
# these endpoints only flip that flag; they never widen the :8000 bind
# (SEC-3569: 127.0.0.1 + tailnet only, unchanged).
CAST_FLAG = os.path.join(HOME, "cast-hls.on")
CAST_HLS_DIR = "/sdcard/Android/data/com.termux/files/cast-hls"
CAST_PORT = int(os.environ.get("CAST_HLS_PORT", "8010"))
FFMPEG = shutil.which("ffmpeg") or "/data/data/com.termux/files/usr/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/data/data/com.termux/files/usr/bin/ffprobe"

TAKE_NAME_RE = re.compile(r"(?:[0-9a-fA-F]{8}-\d+|final-[a-z0-9][a-z0-9-]{0,40}-v\d+)\.(wav|mp3|bin)")
VO_NAME_RE = re.compile(r"vo-\d+-[a-z0-9]{6}\.(wav|mp3|m4a|ogg|webm)")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")

def _audio_name_ok(n):
    return bool(TAKE_NAME_RE.fullmatch(str(n or "")))

def _vo_name_ok(n):
    return bool(VO_NAME_RE.fullmatch(str(n or "")))

def _slug_ok(s):
    return bool(SLUG_RE.fullmatch(str(s or "")))

def _load_projects():
    try:
        with open(COMPOSE_PROJ) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def _save_projects(d):
    os.makedirs(COMPOSE_DIR, exist_ok=True)
    tmp = COMPOSE_PROJ + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, COMPOSE_PROJ)

def _proj_ensure(projects, slug, name=None, brief=None):
    slug = str(slug or "").strip().lower()
    if not _slug_ok(slug):
        return None, "bad project slug"
    p = projects.get(slug)
    if p is None:
        p = {"name": name or slug, "created": int(time.time()), "brief": {},
             "takes": [], "layers": [], "marks": {}, "produced": []}
        projects[slug] = p
    if name:
        p["name"] = name
    if isinstance(brief, dict) and brief:
        cur = p.setdefault("brief", {})
        for k, v in brief.items():
            if v not in (None, ""):
                cur[k] = v
    return slug, None

def _pend_write(task_id, info):
    try:
        os.makedirs(COMPOSE_PENDING, exist_ok=True)
        with open(os.path.join(COMPOSE_PENDING, str(task_id) + ".json"), "w") as f:
            json.dump(info, f)
    except Exception:
        pass

def _pend_read(task_id):
    try:
        fp = os.path.join(COMPOSE_PENDING, str(task_id) + ".json")
        if os.path.exists(fp):
            with open(fp) as f:
                d = json.load(f)
            os.remove(fp)
            return d if isinstance(d, dict) else None
    except Exception:
        pass
    return None

def _prov_find(file_name):
    try:
        if not os.path.exists(COMPOSE_PROV):
            return None
        last = None
        for line in open(COMPOSE_PROV):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("file") == file_name:
                last = r
        return last
    except Exception:
        return None

def transcribe(audio_b64, filename="voice.webm"):
    blob = base64.b64decode(audio_b64)
    fn = re.sub(r"[^A-Za-z0-9._-]", "-", filename or "voice.webm")
    bnd = "----chaba" + str(int(time.time() * 1000))
    data = b"".join([
        f"--{bnd}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{WHISPER_MODEL}\r\n".encode(),
        f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fn}\"\r\nContent-Type: audio/webm\r\n\r\n".encode(),
        blob,
        f"\r\n--{bnd}--\r\n".encode(),
    ])
    r = urllib.request.Request(WHISPER, data=data, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        return json.loads(resp.read() or b"{}")

def voice(body):
    audio = str(body.get("audio_b64") or body.get("audio") or "")
    if not audio:
        return 400, {"error": "audio_b64 required"}
    try:
        res = transcribe(audio, str(body.get("filename") or "voice.webm"))
    except Exception as e:
        return 502, {"error": f"asr failed: {e}"}
    text = str(res.get("text") or res.get("transcript") or "").strip()
    if not text:
        return 502, {"error": "empty transcript", "raw": res}
    cid = str(body.get("card_id") or "").strip()
    target = str(body.get("target") or ("comment" if cid else "inbox"))
    if target == "comment" and cid:
        code, d = api("POST", "/comment", {"id": cid, "from": "tony", "text": "voice: " + text})
    else:
        code, d = api("POST", "/inbox", {"text": "voice: " + text, "owner": "tony"})
    return code or 502, {"transcript": text, "posted": d}

def vision(body):
    img = str(body.get("image_b64") or body.get("image") or "")
    if not img:
        return 400, {"error": "image_b64 required"}
    if not GEMINI_KEY:
        return 500, {"error": "no gemini key in ~/gemini.env"}
    prompt = str(body.get("prompt") or "Describe this photo concisely: objects, scene, and transcribe any readable text.")
    mime = str(body.get("mime") or "image/jpeg")
    payload = {"contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": img}}]}]}
    r = urllib.request.Request(GEMINI_URL + "?key=" + GEMINI_KEY,
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            res = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return 502, {"error": f"gemini {e.code}: {e.read()[:200].decode(errors='replace')}"}
    except Exception as e:
        return 502, {"error": f"gemini failed: {e}"}
    try:
        text = res["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return 502, {"error": "bad gemini response", "raw": str(res)[:300]}
    cid = str(body.get("card_id") or "").strip()
    target = str(body.get("target") or ("comment" if cid else "inbox"))
    if target == "comment" and cid:
        code, d = api("POST", "/comment", {"id": cid, "from": "tony", "text": "vision: " + text})
    else:
        code, d = api("POST", "/inbox", {"text": "vision: " + text, "owner": "tony"})
    return code or 502, {"description": text, "posted": d}

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=25) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": f"board-api unreachable: {e}"}

DEBUG_TOKEN = "7bb8c35fac27df3ecf30629d1557eea3d8481b7639d8b2e24760fc17c2749116"
APP_DEBUG = "http://127.0.0.1:8001"

def app_proxy(method, path, query="", body=None):
    """Forward to the app's loopback DebugServer (OPS-3535). Loopback is
    shared phone-wide, so Termux reaches the app even with no network.
    Returns (status, ctype, bytes)."""
    url = APP_DEBUG + path + (("?" + query) if query else "")
    data = body.encode() if isinstance(body, str) else body
    r = urllib.request.Request(url, data=data, method=method,
        headers={"X-Debug-Token": DEBUG_TOKEN,
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.headers.get("Content-Type",
                "application/octet-stream"), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, "application/json", e.read()[:4000]
    except Exception as e:
        return 0, "application/json", json.dumps(
            {"error": f"app debug unreachable: {e}"}).encode()

# ---- live vitals for /status.json (card fleet-status-phone-vitals-lane) --
# ~/status.json was written by telemetry.py, RETIRED 2026-12-23 (OPS-3149),
# so the file on disk is a frozen snapshot. status_doc() overlays live
# vitals collected here — termux-api (battery/wifi/telephony) + /proc +
# statvfs — onto that file on every GET. fleet-status.py's phone lane
# consumes this endpoint, so the spec fields (battery_pct,
# battery_temp_c, wifi_rssi, mem_avail_mb, storage_free, net_type) go
# live again whenever phoneapp can run. Every probe is fail-soft: a
# missing termux-api binary or dead sensor just yields fewer keys, and
# when NOTHING resolves the frozen file is served untouched — its own
# timestamp keeps reporting true staleness instead of a fresh lie.
TERMUX_BIN = os.path.join(
    os.environ.get("PREFIX", "/data/data/com.termux/files/usr"), "bin")


def _termux_api(cmd, timeout=2):
    """One termux-api JSON call -> dict|None. Never raises."""
    exe = os.path.join(TERMUX_BIN, cmd)
    if not os.path.exists(exe):
        exe = shutil.which(cmd) or ""
    if not exe:
        return None
    try:
        r = subprocess.run([exe], capture_output=True, text=True,
                           timeout=timeout)
        if r.returncode != 0:
            return None
        d = json.loads(r.stdout or "{}")
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _proc_meminfo_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return None


def _statvfs_free_bytes(path):
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize
    except Exception:
        return None


def _proc_uptime_s():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except Exception:
        return None


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def live_vitals():
    """Best-effort live vitals dict — only keys that resolved are set."""
    v = {}
    batt = _termux_api("termux-battery-status")
    if batt:
        if _is_num(batt.get("percentage")):
            v["battery_pct"] = batt["percentage"]
        if _is_num(batt.get("temperature")):  # tenths of degC
            v["battery_temp_c"] = round(batt["temperature"] / 10.0, 1)
        st = str(batt.get("status") or "").strip().lower()
        if st:
            v["battery_status"] = st
    wifi = _termux_api("termux-wifi-connectioninfo")
    tel = _termux_api("termux-telephony-deviceinfo")
    if wifi:
        if _is_num(wifi.get("rssi")):
            v["wifi_rssi"] = int(wifi["rssi"])
        if str(wifi.get("supplicant_state") or "") == "COMPLETED":
            v["net_type"] = "wifi"
            ssid = str(wifi.get("ssid") or "").strip()
            if ssid:
                v["wifi_ssid"] = ssid
            ip = str(wifi.get("ip") or "").strip()
            if ip:
                v["wifi_ip"] = ip
    if tel:
        if str(tel.get("data_state") or "").upper() == "CONNECTED":
            nt = str(tel.get("network_type") or "").strip().lower()
            if "net_type" not in v:
                v["net_type"] = nt or "mobile"
        op = str(tel.get("network_operator")
                 or tel.get("sim_operator") or "").strip()
        if op:
            v["tel_operator"] = op
    if (wifi is not None or tel is not None) and "net_type" not in v:
        v["net_type"] = "none"
    mem = _proc_meminfo_mb()
    if mem is not None:
        v["mem_avail_mb"] = mem
    free = _statvfs_free_bytes(HOME)
    if free is not None:
        v["storage_free"] = free  # bytes — fleet-status auto-scales
    up = _proc_uptime_s()
    if up is not None:
        v["uptime_s"] = int(up)
    return v


# Every field live_vitals() can refresh, plus the stale alias names
# fleet-status.py also reads — purged before the live overlay so a
# week-old value can never render under a fresh ts.
_REFRESHABLE = ("battery_pct", "batt_pct", "battery_temp_c",
                "batt_temp_c", "battery_status", "wifi_rssi", "rssi",
                "wifi_ssid", "wifi_ip", "net_type", "net",
                "tel_operator", "sim_operator", "mem_avail_mb",
                "mem_free_mb", "storage_free", "disk_free",
                "uptime_s", "uptime")


def status_doc():
    """Merged status doc: frozen ~/status.json + live vitals overlay.
    When any live vitals resolve, refreshable fields show ONLY live
    values (stale aliases are purged) and `ts` is stamped now; when
    nothing resolves the file is served untouched so its own timestamp
    keeps telling the truth about staleness."""
    try:
        with open(os.path.join(HOME, "status.json")) as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            doc = {}
    except Exception:
        doc = {}
    live = live_vitals()
    if live:
        for k in _REFRESHABLE:
            doc.pop(k, None)
        doc.update(live)
        doc["ts"] = time.time()
        doc["vitals_src"] = "phoneapp-live"
    return doc


def _viz_post(payload):
    data = json.dumps(payload).encode()
    r = urllib.request.Request(VIZ_API, data=data, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": f"viz bridge unreachable: {e}"}

def _viz_nd_fallback(payload):
    """Old bridges accept only src/tracks — fold nd/preset/action into
    nd:// refs appended to tracks (OPS-3335 compat; page resolves each
    entry, nd://cmd/* are commands). Never clobbers an explicit src."""
    p = dict(payload)
    nd = p.pop("navidrome", None)
    preset = p.pop("preset", None)
    action = p.pop("action", None)
    refs = []
    if nd is not None:
        if isinstance(nd, str):
            refs.append(nd if nd.startswith("nd://") else "nd://" + nd)
        else:
            k, v = next(iter(nd.items()), (None, None))
            refs.append("nd://latest" if k == "latest" else f"nd://{k}/{v}")
    if preset:
        refs.append(f"nd://preset/{preset}")
    if action:
        refs.append(f"nd://cmd/{action}")
    if refs:
        existing = []
        if p.get("src"):
            existing.append(p.pop("src"))
        existing += p.get("tracks") or []
        p["tracks"] = (existing + refs)[:50]
    return p

def vizsend(body):
    src = str(body.get("src") or "").strip()
    action = str(body.get("action") or "").strip().lower()
    preset = str(body.get("preset") or "").strip().lower()
    nd = body.get("navidrome")
    if isinstance(nd, str):
        nd = nd.strip() or None
    elif isinstance(nd, dict):
        nd = {k: str(v).strip() for k, v in nd.items() if str(v).strip()} or None
    else:
        nd = None
    if not (src or action or preset or nd):
        return 400, {"error": "src, action, preset or navidrome required"}
    payload = {}
    if src:
        payload["src"] = src
    theme = str(body.get("theme") or "").strip()
    if theme:
        payload["theme"] = theme
    payload["viz"] = bool(body.get("viz", True))
    if action:
        payload["action"] = action
    if preset:
        payload["preset"] = preset
    if nd:
        payload["navidrome"] = nd
    code, d = _viz_post(payload)
    if code == 400 and (action or preset or nd) and not src:
        code, d = _viz_post(_viz_nd_fallback(payload))
        if code == 200:
            d = dict(d or {})
            d["compat"] = "nd:// src encoding (old bridge)"
    return code, d

def viznow():
    try:
        with urllib.request.urlopen(VIZ_NOW, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except Exception as e:
        return 0, {"error": f"viz-now unreachable: {e}"}

def vizplay(body):
    if body.get("stop"):
        subprocess.run(["pkill", "-f", "usr/bin/mpv"], capture_output=True)
        return 200, {"ok": True, "stopped": True}
    src = str(body.get("src") or "").strip()
    if not src:
        c, d = viznow()
        src = str((d.get("viz") or {}).get("src") or "").strip()
    if not src.startswith("/"):
        return 400, {"error": "src must be a web path like /apps/viz/samples/x.mp3"}
    name = re.sub(r"[^A-Za-z0-9._-]", "-", src.rsplit("/", 1)[-1]) or "track.bin"
    os.makedirs(VIZ_CACHE, exist_ok=True)
    local = os.path.join(VIZ_CACHE, name)
    if not os.path.exists(local) or os.path.getsize(local) == 0:
        try:
            req = urllib.request.Request(VIZ_WEB + src)
            with urllib.request.urlopen(req, timeout=60) as r, open(local, "wb") as f:
                shutil.copyfileobj(r, f)
        except Exception as e:
            return 502, {"error": f"download failed: {e}"}
    subprocess.run(["pkill", "-f", "usr/bin/mpv"], capture_output=True)
    log = open(os.path.expanduser("~/mpv-viz.log"), "ab")
    subprocess.Popen([MPV, "--no-video", "--really-quiet", "--cache=yes", "--volume=100", local],
                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return 200, {"ok": True, "playing": name, "src": src}

def _ib(method, path, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(IB_BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": f"input-bridge unreachable: {e}"}

def compose_screens():
    code, d = _ib("GET", "/displays")
    if code != 200:
        return code or 502, d
    screens = []
    for s in (d.get("screens") or []):
        if not s.get("connected") or s.get("lifecycle") == "stale" or s.get("silent_socket"):
            continue
        screens.append({"screen": s.get("screen"),
                        "label": s.get("label") or s.get("name"),
                        "state": s.get("state"), "lifecycle": s.get("lifecycle")})
    return 200, {"screens": screens}

def compose_cast(body):
    name = str(body.get("name") or "")
    if not _audio_name_ok(name):
        return 400, {"error": "bad name"}
    if not os.path.exists(os.path.join(COMPOSE_DIR, name)):
        return 404, {"error": "not found"}
    try:
        screen = int(body.get("screen"))
    except (TypeError, ValueError):
        return 400, {"error": "screen required"}
    url = SELF_EDGE + "/api/compose_audio?name=" + quote(name)
    code, d = _ib("POST", "/pub", {"screen": screen,
                 "msg": {"type": "audio", "url": url}})
    if code != 200:
        return code or 502, d
    return 200, {"ok": True, "screen": screen,
                 "delivered": d.get("delivered"), "url": url}

def cast_lan_ip():
    """LAN IPv4 for the Chromecast URL. hls-serve's /healthz is
    authoritative (same iface scan its bind uses); UDP-connect route
    lookup is the fallback when the server isn't up yet."""
    try:
        with urllib.request.urlopen(
                "http://127.0.0.1:%d/healthz" % CAST_PORT, timeout=3) as r:
            ip = json.loads(r.read() or b"{}").get("lan_ip")
            if ip:
                return ip
    except Exception:
        pass
    import socket
    for dst in ("192.168.2.1", "192.168.1.1"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((dst, 80))   # route lookup only — no packets sent
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith(("127.", "169.254.", "100.")):
                return ip
        except Exception:
            continue
    return None


def cast_status():
    st = {"enabled": os.path.exists(CAST_FLAG)}
    pl = os.path.join(CAST_HLS_DIR, "live.m3u8")
    try:
        st["playlist_age_s"] = round(time.time() - os.path.getmtime(pl), 1)
        st["playlist_bytes"] = os.path.getsize(pl)
    except OSError:
        st["playlist_age_s"] = None
    try:
        st["ts_buffered"] = len([f for f in os.listdir(CAST_HLS_DIR)
                                 if f.startswith("seg_") and f.endswith(".ts")])
    except OSError:
        st["ts_buffered"] = 0
    ip = cast_lan_ip()
    st["lan_ip"] = ip
    st["url"] = ("http://%s:%d/hls/live.m3u8" % (ip, CAST_PORT)) if ip else None
    # best-effort Shizuku/rish readiness — explains a silent pipeline
    try:
        r = subprocess.run(["rish", "-c", "id -u"], capture_output=True,
                           timeout=5, text=True)
        st["rish_uid"] = r.stdout.strip() or None
    except Exception:
        st["rish_uid"] = None
    return 200, st


def cast_set(enable):
    if enable:
        if not os.path.exists(CAST_FLAG):
            open(CAST_FLAG, "w").close()   # create only — never re-touch
        # an existing flag keeps its mtime: cast-hls.sh uses flag-mtime vs
        # playlist-mtime to detect a fresh session vs a svc.sh respawn.
        return 200, {"ok": True, "enabled": True,
                     "note": "pipeline starts within ~10s (svc tick); "
                             "TV playback is driven by scripts/phone/cast-tv.sh"}
    try:
        os.remove(CAST_FLAG)
    except FileNotFoundError:
        pass
    return 200, {"ok": True, "enabled": False,
                 "note": "pipeline exits within one segment; "
                         "hls-serve closes :%d" % CAST_PORT}


def kkapi(method, path, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    hdr = {"Content-Type": "application/json"}
    if KK_API_KEY:
        hdr["Authorization"] = "Bearer " + KK_API_KEY
    r = urllib.request.Request(KK_API + path, data=data, method=method, headers=hdr)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            payload = resp.read()
            return resp.status, payload if raw else json.loads(payload or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": f"kk-mac api unreachable: {e}"}

def _kkapi_multipart(path, fields, file_field, file_name, file_bytes, file_ct):
    bnd = "----chaba" + str(int(time.time() * 1000))
    parts = []
    for k, v in fields.items():
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                      % (bnd, k, v)).encode())
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                  % (bnd, file_field, file_name, file_ct)).encode())
    parts.append(file_bytes)
    parts.append(("\r\n--%s--\r\n" % bnd).encode())
    data = b"".join(parts)
    hdr = {"Content-Type": "multipart/form-data; boundary=" + bnd}
    if KK_API_KEY:
        hdr["Authorization"] = "Bearer " + KK_API_KEY
    r = urllib.request.Request(KK_API + path, data=data, method="POST", headers=hdr)
    try:
        with urllib.request.urlopen(r, timeout=600) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode(errors="replace")}
    except Exception as e:
        return 0, {"error": f"kk-mac api unreachable: {e}"}

def _wav_duration(path):
    try:
        import wave
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None

def _media_duration(path):
    d = _wav_duration(path)
    if d:
        return d
    try:
        out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", path], capture_output=True, text=True, timeout=20)
        return float((out.stdout or "").strip())
    except Exception:
        return None

def compose_release(body):
    if not KK_API_KEY:
        return 500, {"error": "no ACESTEP_API_KEY in ~/acestep.env"}
    prompt = str(body.get("prompt") or body.get("caption") or "").strip()
    repaint = body.get("repaint") if isinstance(body.get("repaint"), dict) else None
    if repaint:
        return compose_repaint(body, repaint, prompt)
    if not prompt:
        return 400, {"error": "prompt required"}
    lyrics = str(body.get("lyrics") or "")
    try:
        duration = float(body.get("duration") or 60)
        steps = int(body.get("inference_steps") or 8)
        batch = int(body.get("batch_size") or 1)
    except (TypeError, ValueError):
        return 400, {"error": "bad numeric param"}
    payload = {
        "prompt": prompt,
        "lyrics": lyrics,
        "audio_duration": duration,
        "audio_format": str(body.get("audio_format") or "wav"),
        "thinking": bool(body.get("thinking")),
        "use_format": bool(body.get("use_format")),
        "use_cot_caption": bool(body.get("use_format")),
        "use_cot_language": bool(body.get("use_format")),
        "inference_steps": steps,
        "batch_size": batch,
        "use_random_seed": True,
    }
    for k_kk, k_body in (("bpm","bpm"),("key_scale","key_scale"),("time_signature","time_signature"),("vocal_language","vocal_language")):
        v = body.get(k_body)
        if v not in (None, ""):
            payload[k_kk] = v
    payload["ai_token"] = KK_API_KEY
    pend = _compose_pending_info(body)
    if pend and pend.get("error"):
        return 400, {"error": pend["error"]}
    code, d = kkapi("POST", "/release_task", payload)
    if code != 200:
        return code or 502, d
    data = d.get("data") or {}
    tid = data.get("task_id")
    if tid and pend:
        _pend_write(tid, pend)
    return 200, {"task_id": tid, "status": data.get("status"),
                 "project": (pend or {}).get("project"),
                 "request": {k: payload[k] for k in ("prompt","lyrics","audio_duration","bpm","key_scale","time_signature","vocal_language","thinking","use_format") if k in payload}}

def _compose_pending_info(body):
    """Build the pending-task record (project/brief/layer bookkeeping) for compose_release."""
    projects = _load_projects()
    slug = str(body.get("project") or "").strip().lower() or None
    brief = body.get("brief") if isinstance(body.get("brief"), dict) else None
    pname = str(body.get("project_name") or "")[:60] or None
    info = {}
    if slug or brief or pname:
        if not slug:
            base = re.sub(r"[^a-z0-9]+", "-", (pname or str(body.get("prompt") or "project"))[:30].lower()).strip("-") or "project"
            slug = base
            n = 2
            while slug in projects:
                slug = "%s-%d" % (base, n); n += 1
        slug, err = _proj_ensure(projects, slug, name=pname, brief=brief)
        if err:
            return {"error": err}
        _save_projects(projects)
        info["project"] = slug
    if body.get("layer"):
        info["layer"] = True
    if body.get("style_note"):
        info["style_note"] = str(body.get("style_note"))[:2000]
    return info or None

def compose_repaint(body, repaint, prompt):
    """Pipeline-4 section regenerate: ACE-Step task_type=repaint with src_audio upload."""
    name = str(repaint.get("name") or "")
    if not _audio_name_ok(name):
        return 400, {"error": "bad source take name"}
    src = os.path.join(COMPOSE_DIR, name)
    if not os.path.exists(src):
        return 404, {"error": "source take not found"}
    try:
        start = float(repaint.get("start"))
        end = repaint.get("end")
        end = float(end) if end not in (None, "") else -1.0
    except (TypeError, ValueError):
        return 400, {"error": "bad repaint range"}
    note = str(repaint.get("note") or prompt or "").strip()
    if not note:
        return 400, {"error": "repaint note/instruction required"}
    prov = _prov_find(name) or {}
    metas = prov.get("metas") or {}
    fields = {
        "prompt": note,
        "instruction": note,
        "lyrics": str(prov.get("lyrics") or "[Instrumental]"),
        "task_type": "repaint",
        "repainting_start": str(start),
        "repainting_end": str(end),
        "audio_format": "wav",
        "inference_steps": str(body.get("inference_steps") or 8),
        "batch_size": "1",
        "use_random_seed": "true",
        "ai_token": KK_API_KEY,
    }
    dur = metas.get("duration") or _media_duration(src)
    if dur:
        fields["audio_duration"] = str(dur)
    for kk_k, meta_k in (("bpm", "bpm"), ("key_scale", "keyscale"), ("time_signature", "timesignature")):
        v = metas.get(meta_k) or metas.get(kk_k)
        if v not in (None, ""):
            fields[kk_k] = str(v)
    for k_kk, k_body in (("bpm","bpm"),("key_scale","key_scale"),("time_signature","time_signature"),("vocal_language","vocal_language")):
        v = body.get(k_body)
        if v not in (None, ""):
            fields[k_kk] = str(v)
    pend = _compose_pending_info(body)
    if pend is None:
        pend = {}
    if pend.get("error"):
        return 400, {"error": pend["error"]}
    with open(src, "rb") as fh:
        blob = fh.read()
    ct = "audio/wav" if name.endswith(".wav") else ("audio/mpeg" if name.endswith(".mp3") else "application/octet-stream")
    code, d = _kkapi_multipart("/release_task", fields, "src_audio", name, blob, ct)
    if code != 200:
        return code or 502, d
    data = d.get("data") or {}
    tid = data.get("task_id")
    pend["repaint_of"] = name
    pend["repaint"] = {"start": start, "end": end, "note": note}
    if tid:
        _pend_write(tid, pend)
    return 200, {"task_id": tid, "status": data.get("status"),
                 "project": pend.get("project"), "repaint_of": name,
                 "request": {"task_type": "repaint", "repainting_start": start, "repainting_end": end, "note": note[:200]}}

def _prov_append(rec):
    try:
        os.makedirs(COMPOSE_DIR, exist_ok=True)
        if rec.get("task_id") and rec.get("file") and _prov_has(rec["task_id"], rec["file"]):
            return
        with open(COMPOSE_PROV, "a") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:
        pass

def _prov_has(task_id, file_name):
    try:
        if not os.path.exists(COMPOSE_PROV):
            return False
        for line in open(COMPOSE_PROV):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("task_id") == task_id and r.get("file") == file_name:
                return True
    except Exception:
        pass
    return False

def compose_status(task_id):
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", str(task_id or "")):
        return 400, {"error": "bad task_id"}
    code, d = kkapi("POST", "/query_result", {"task_id_list": [task_id], "ai_token": KK_API_KEY})
    if code != 200:
        return code or 502, d
    items = (d.get("data") or [])
    if not items:
        return 404, {"error": "task not found"}
    it = items[0]
    st = it.get("status")
    try:
        results = json.loads(it.get("result") or "[]")
    except Exception:
        results = []
    if st == 0:
        r0 = results[0] if results else {}
        return 200, {"done": False, "progress": r0.get("progress"), "stage": r0.get("stage")}
    if st == 2:
        r0 = results[0] if results else {}
        _pend_read(task_id)
        return 200, {"done": True, "failed": True, "error": r0.get("error") or "generation failed"}
    os.makedirs(COMPOSE_DIR, exist_ok=True)
    pend = _pend_read(task_id)
    files = []
    for i, r in enumerate(results):
        fpath = str(r.get("file") or "")
        if not fpath:
            continue
        ext = ".mp3" if ".mp3" in fpath else (".wav" if ".wav" in fpath else ".bin")
        name = "%s-%d%s" % (task_id[:8], i, ext)
        local = os.path.join(COMPOSE_DIR, name)
        if not os.path.exists(local) or os.path.getsize(local) == 0:
            code2, blob = kkapi("GET", fpath, raw=True)
            if code2 != 200 or not isinstance(blob, (bytes, bytearray)):
                return code2 or 502, {"error": f"audio download failed: {blob}"}
            with open(local, "wb") as fh:
                fh.write(blob)
        files.append({"name": name, "bytes": os.path.getsize(local)})
        prec = {
            "ts": int(time.time()), "task_id": task_id, "file": name,
            "prompt": r.get("prompt"), "lyrics": r.get("lyrics"),
            "metas": r.get("metas"), "seed_value": r.get("seed_value"),
            "dit_model": r.get("dit_model"), "lm_model": r.get("lm_model"),
            "create_time": r.get("create_time"),
        }
        if pend:
            if pend.get("project"):
                prec["project"] = pend["project"]
            if pend.get("layer"):
                prec["layer"] = True
            if pend.get("repaint_of"):
                prec["repaint_of"] = pend["repaint_of"]
                prec["repaint"] = pend.get("repaint")
            if pend.get("style_note"):
                prec["style_note"] = pend["style_note"]
        _prov_append(prec)
    if pend and pend.get("project"):
        projects = _load_projects()
        p = projects.get(pend["project"])
        if p is not None:
            bucket = p.setdefault("layers" if pend.get("layer") else "takes", [])
            for f in files:
                nm = f["name"]
                if nm not in bucket:
                    bucket.append(nm)
            if pend.get("style_note") and not p.get("style_note_text"):
                p["style_note_text"] = pend["style_note"]
            _save_projects(projects)
    r0 = results[0] if results else {}
    return 200, {"done": True, "files": files, "metas": r0.get("metas"),
                 "seed": r0.get("seed_value"), "dit_model": r0.get("dit_model"),
                 "lm_model": r0.get("lm_model"), "prompt": r0.get("prompt"),
                 "project": (pend or {}).get("project")}

def compose_list():
    os.makedirs(COMPOSE_DIR, exist_ok=True)
    prov = []
    if os.path.exists(COMPOSE_PROV):
        for line in open(COMPOSE_PROV):
            try:
                prov.append(json.loads(line))
            except Exception:
                pass
    takes = []
    finals = []
    for name in sorted(os.listdir(COMPOSE_DIR), reverse=True):
        p = os.path.join(COMPOSE_DIR, name)
        if not os.path.isfile(p):
            continue
        if re.fullmatch(r"[0-9a-fA-F]{8}-\d+\.(wav|mp3|bin)", name):
            takes.append({"name": name, "bytes": os.path.getsize(p)})
            if len(takes) >= 40:
                break
        elif re.fullmatch(r"final-[a-z0-9][a-z0-9-]{0,40}-v\d+\.wav", name):
            finals.append({"name": name, "bytes": os.path.getsize(p)})
    projects = _load_projects()
    psum = {}
    for slug, p in projects.items():
        marks = p.get("marks") or {}
        psum[slug] = {
            "name": p.get("name") or slug,
            "brief": p.get("brief") or {},
            "style_note": bool(p.get("style_note") or p.get("style_note_text")),
            "takes": len(p.get("takes") or []),
            "layers": len(p.get("layers") or []),
            "marks": sum(len(v) for v in marks.values() if isinstance(v, list)),
            "produced": len(p.get("produced") or []),
        }
    return 200, {"takes": takes[:40], "finals": finals[:20],
                 "projects": psum, "project_detail": projects,
                 "provenance_tail": prov[-40:]}

def compose_play(body):
    if body.get("stop"):
        subprocess.run(["pkill", "-f", "usr/bin/mpv"], capture_output=True)
        return 200, {"ok": True, "stopped": True}
    name = str(body.get("name") or "")
    if not _audio_name_ok(name):
        return 400, {"error": "bad name"}
    local = os.path.join(COMPOSE_DIR, name)
    if not os.path.exists(local):
        return 404, {"error": "not found"}
    subprocess.run(["pkill", "-f", "usr/bin/mpv"], capture_output=True)
    log = open(os.path.expanduser("~/mpv-compose.log"), "ab")
    subprocess.Popen([MPV, "--no-video", "--really-quiet", "--cache=yes", "--volume=100", local],
                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return 200, {"ok": True, "playing": name}

def compose_voice_brief(body):
    """Pipeline-1 voice brief: transcribe KK's spoken brief, return text for the vibe field."""
    audio = str(body.get("audio_b64") or body.get("audio") or "")
    if not audio:
        return 400, {"error": "audio_b64 required"}
    try:
        res = transcribe(audio, str(body.get("filename") or "brief.webm"))
    except Exception as e:
        return 502, {"error": f"asr failed: {e}"}
    text = str(res.get("text") or res.get("transcript") or "").strip()
    if not text:
        return 502, {"error": "empty transcript", "raw": res}
    return 200, {"text": text}

def _gemini_text(prompt_text):
    if not GEMINI_KEY:
        return None, "no gemini key"
    payload = {"contents": [{"parts": [{"text": prompt_text}]}]}
    r = urllib.request.Request(GEMINI_URL + "?key=" + GEMINI_KEY,
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            res = json.loads(resp.read() or b"{}")
        return res["candidates"][0]["content"]["parts"][0]["text"].strip(), None
    except Exception as e:
        return None, str(e)

def _style_note_fallback(brief, references):
    b = brief or {}
    parts = []
    for k, label in (("genre","genre"),("mood","mood"),("instrumentation","instrumentation"),
                     ("reference_vibe","reference vibe"),("vibe","vibe")):
        v = str(b.get(k) or "").strip()
        if v:
            parts.append("%s: %s" % (label, v))
    if references:
        parts.append("references (style notes only, never copy): " + "; ".join(references[:6]))
    note = {
        "tempo_feel": str(b.get("bpm") or "match reference vibe"),
        "key_feel": str(b.get("key_scale") or "choose to suit mood"),
        "instrumentation": str(b.get("instrumentation") or b.get("genre") or "as described"),
        "harmonic_feel": "diatonic, serve the mood",
        "mood_arc": str(b.get("mood") or "steady"),
        "mix_notes": "keep music under voiceover; leave headroom",
        "reference_descriptors": references[:6],
        "prompt_suffix": "; ".join(parts)[:400],
        "generated_by": "fallback-template",
    }
    return note

def compose_style_note(body):
    """Pipeline-2 inspiration search: turn brief + reference descriptions into a
    structured style NOTE (descriptive only — never audio to copy)."""
    brief = body.get("brief") if isinstance(body.get("brief"), dict) else {}
    text = str(body.get("text") or "").strip()
    refs = body.get("references")
    if isinstance(refs, str):
        refs = [r.strip() for r in refs.splitlines() if r.strip()]
    references = [str(r)[:200] for r in (refs or [])][:8]
    prompt_text = (
        "You are a music-supervisor assistant. From the brief and reference descriptions below, "
        "output ONLY a JSON object (no prose, no markdown fences) with keys: "
        "tempo_feel, key_feel, instrumentation, harmonic_feel, mood_arc, mix_notes, "
        "reference_descriptors (array of short strings), prompt_suffix (one-sentence style caption "
        "usable as a music-generation prompt). Rules: translate references into production terms "
        "(tempo, instrumentation, harmonic feel, mix energy). Descriptive style notes ONLY — never "
        "suggest copying melodies, lyrics, or audio from any artist.\n\n"
        "Brief: %s\nFree text: %s\nReferences: %s" % (
            json.dumps(brief)[:1500], text[:800], "; ".join(references)[:800] or "none"))
    raw, err = _gemini_text(prompt_text)
    note = None
    if raw:
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            cand = json.loads(m.group(0)) if m else None
            if isinstance(cand, dict) and cand.get("prompt_suffix"):
                note = cand
        except Exception:
            note = None
    if note is None:
        note = _style_note_fallback(brief, references)
        note["llm_error"] = err
    note["generated_by"] = "gemini" if raw and not note.get("llm_error") else "fallback-template"
    note["ts"] = int(time.time())
    slug = str(body.get("project") or "").strip().lower()
    if slug:
        projects = _load_projects()
        p = projects.get(slug)
        if p is not None:
            p["style_note"] = note
            if note.get("prompt_suffix"):
                p["style_note_text"] = note["prompt_suffix"]
            _save_projects(projects)
    return 200, {"note": note, "project": slug or None}

def compose_project(body):
    """Create/update a composer project (brief + style note store for take versioning)."""
    projects = _load_projects()
    slug = str(body.get("slug") or body.get("project") or "").strip().lower()
    name = str(body.get("name") or "")[:60] or None
    brief = body.get("brief") if isinstance(body.get("brief"), dict) else None
    if not slug:
        base = re.sub(r"[^a-z0-9]+", "-", (name or "project").lower()).strip("-") or "project"
        slug = base
        n = 2
        while slug in projects:
            slug = "%s-%d" % (base, n); n += 1
    slug, err = _proj_ensure(projects, slug, name=name, brief=brief)
    if err:
        return 400, {"error": err}
    p = projects[slug]
    if isinstance(body.get("style_note"), dict):
        p["style_note"] = body["style_note"]
        if body["style_note"].get("prompt_suffix"):
            p["style_note_text"] = body["style_note"]["prompt_suffix"]
    if isinstance(body.get("style_note_text"), str):
        p["style_note_text"] = body["style_note_text"][:2000]
    _save_projects(projects)
    return 200, {"ok": True, "project": slug, "name": p.get("name")}

def compose_mark(body):
    """Pipeline-4 section mark: timestamped verdict on a take (keep/too-busy/wrong-mood/idea)."""
    slug = str(body.get("project") or "").strip().lower()
    take = str(body.get("take") or "")
    if not _slug_ok(slug) or not _audio_name_ok(take):
        return 400, {"error": "bad project/take"}
    label = str(body.get("label") or "idea").strip().lower()
    if label not in ("keep", "too-busy", "wrong-mood", "idea", "fix"):
        return 400, {"error": "bad label"}
    try:
        start = float(body.get("start"))
        end = body.get("end")
        end = float(end) if end not in (None, "") else None
    except (TypeError, ValueError):
        return 400, {"error": "bad range"}
    projects = _load_projects()
    p = projects.get(slug)
    if p is None:
        return 404, {"error": "project not found"}
    marks = p.setdefault("marks", {})
    lst = marks.setdefault(take, [])
    rec = {"start": start, "end": end, "label": label,
           "note": str(body.get("note") or "")[:300], "ts": int(time.time())}
    lst.append(rec)
    _save_projects(projects)
    return 200, {"ok": True, "project": slug, "take": take, "mark": rec, "count": len(lst)}

def _compose_mix_filter(n_music, has_vo, music_vol, pad_to=None):
    """Build the ffmpeg filter graph: amix music layers; sidechain-duck music
    under the voiceover (yt-voice-dub precedent: VO level-normalized +
    sidechaincompress keyed on it via asplit, music bed at music_vol).
    NOTE: loudnorm is NOT used — its 192kHz lookahead truncates short inputs
    and is far too slow on the phone; speechnorm/dynaudnorm are the fast
    speech/music equivalents. sidechaincompress also stops when its KEY
    input ends, so both branches are apad-padded to pad_to (max input
    duration) to keep the music bed alive under/after the VO."""
    parts = []
    for i in range(n_music):
        parts.append("[%d:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[m%d]" % (i, i))
    if n_music == 1:
        parts.append("[m0]anull[mus0]")
    else:
        parts.append("".join("[m%d]" % i for i in range(n_music))
                     + "amix=inputs=%d:duration=longest:normalize=0[mus0]" % n_music)
    mus_chain = "[mus0]volume=%.3f" % music_vol
    if pad_to:
        mus_chain += ",apad=whole_dur=%.3f" % pad_to
    parts.append(mus_chain + "[mus]")
    if has_vo:
        vi = n_music
        vo_chain = ("[%d:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                    "speechnorm" % vi)
        if pad_to:
            vo_chain += ",apad=whole_dur=%.3f" % pad_to
        parts.append(vo_chain + ",asplit=2[vo][sc]")
        parts.append("[mus][sc]sidechaincompress=threshold=0.015:ratio=12:"
                     "attack=15:release=500:makeup=1[musd]")
        parts.append("[vo][musd]amix=inputs=2:duration=longest:normalize=0[a]")
    else:
        parts.append("[mus]dynaudnorm=f=150:g=15[a]")
    return ";".join(parts)

def compose_mix(body):
    """Pipeline-5 produce: mix takes/layers (+ optional voiceover duck) -> final-*.wav."""
    if not os.path.exists(FFMPEG):
        return 500, {"error": "ffmpeg not installed on phone"}
    takes = body.get("takes")
    if not isinstance(takes, list):
        takes = []
    names = []
    for t in takes:
        t = str(t or "")
        if _audio_name_ok(t) and re.match(r"[0-9a-fA-F]{8}-\d+\.(wav|mp3|bin)$", t):
            if os.path.exists(os.path.join(COMPOSE_DIR, t)):
                names.append(t)
    if not names:
        slug = str(body.get("project") or "").strip().lower()
        projects = _load_projects()
        p = projects.get(slug) if _slug_ok(slug) else None
        if p is None:
            return 400, {"error": "no takes selected and no project fallback"}
        for t in (p.get("takes") or []) + (p.get("layers") or []):
            if _audio_name_ok(t) and os.path.exists(os.path.join(COMPOSE_DIR, t)):
                names.append(t)
        if not names:
            return 400, {"error": "project has no audio files"}
    vo_name = str(body.get("voiceover") or "")
    vo_path = None
    if vo_name:
        if not _vo_name_ok(vo_name):
            return 400, {"error": "bad voiceover name"}
        cand = os.path.join(COMPOSE_VO, vo_name)
        if not os.path.exists(cand):
            return 404, {"error": "voiceover not found"}
        vo_path = cand
    inputs = [os.path.join(COMPOSE_DIR, n) for n in names]
    if vo_path:
        inputs.append(vo_path)
    try:
        duck = float(body.get("duck") or 0.55)
        duck = max(0.1, min(1.0, duck))
    except (TypeError, ValueError):
        duck = 0.55
    slug = str(body.get("project") or "").strip().lower()
    if not _slug_ok(slug):
        slug = "mix"
    v = 1
    while os.path.exists(os.path.join(COMPOSE_DIR, "final-%s-v%d.wav" % (slug, v))):
        v += 1
    out_name = "final-%s-v%d.wav" % (slug, v)
    out_path = os.path.join(COMPOSE_DIR, out_name)
    durs = [d for d in (_media_duration(p) for p in inputs) if d]
    pad_to = max(durs) if (vo_path and durs) else None
    fc = _compose_mix_filter(len(names), bool(vo_path), duck, pad_to=pad_to)
    cmd = [FFMPEG, "-y", "-v", "error"]
    for p in inputs:
        cmd += ["-i", p]
    cmd += ["-filter_complex", fc, "-map", "[a]"]
    if pad_to:
        cmd += ["-t", "%.3f" % (pad_to + 0.5)]
    cmd += ["-c:a", "pcm_s16le", out_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except Exception as e:
        return 500, {"error": "ffmpeg failed: %s" % e}
    if r.returncode != 0 or not os.path.exists(out_path):
        return 500, {"error": "ffmpeg rc=%s: %s" % (r.returncode, (r.stderr or "")[-300:])}
    _prov_append({
        "ts": int(time.time()), "type": "final_mix", "file": out_name,
        "project": slug if _slug_ok(slug) else None,
        "inputs": names, "voiceover": vo_name or None, "duck": duck,
        "bytes": os.path.getsize(out_path),
    })
    projects = _load_projects()
    p = projects.get(slug)
    if p is not None:
        p.setdefault("produced", []).append(out_name)
        _save_projects(projects)
    return 200, {"ok": True, "name": out_name, "bytes": os.path.getsize(out_path),
                 "inputs": names, "voiceover": vo_name or None, "duck": duck}

def compose_voiceover(body):
    """Store a voiceover take for duck-under mixing (base64 upload)."""
    audio = str(body.get("audio_b64") or body.get("audio") or "")
    if not audio:
        return 400, {"error": "audio_b64 required"}
    try:
        blob = base64.b64decode(audio)
    except Exception:
        return 400, {"error": "bad base64"}
    if len(blob) < 1000 or len(blob) > 60 * 1024 * 1024:
        return 400, {"error": "bad size"}
    ext = ".webm"
    mime = str(body.get("mime") or "")
    fn = str(body.get("filename") or "")
    if ".wav" in fn or "wav" in mime:
        ext = ".wav"
    elif ".mp3" in fn or "mpeg" in mime or ".mp3" in mime:
        ext = ".mp3"
    elif ".m4a" in fn or "mp4" in mime or "aac" in mime:
        ext = ".m4a"
    elif ".ogg" in fn or "ogg" in mime:
        ext = ".ogg"
    os.makedirs(COMPOSE_VO, exist_ok=True)
    name = "vo-%d-%s%s" % (int(time.time()), os.urandom(3).hex(), ext)
    with open(os.path.join(COMPOSE_VO, name), "wb") as f:
        f.write(blob)
    return 200, {"ok": True, "name": name, "bytes": len(blob)}

COMPOSE_HTML = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>KK Composer</title><style>
html{font-size:16px}
body{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#1a1a2e;color:#e2e8f0}
#topbar{background:#16213e;border-bottom:1px solid #334155;padding:8px 10px;display:flex;align-items:center;gap:8px;position:sticky;top:0;z-index:5}
#topbar .dot{width:8px;height:8px;border-radius:50%;background:#34d399;flex:0 0 auto}
#topbar .brand{font-weight:700;font-size:15px;color:#f1f5f9}
#topbar .dim{color:#64748b;font-size:12px}
#topbar .ts{margin-left:auto;font-size:11px;color:#64748b}
.wrap{max-width:640px;margin:0 auto;padding:10px}
.card{background:#16213e;border:1px solid #232f52;border-radius:10px;padding:12px;margin-bottom:10px}
.card .vt{font-size:11px;color:#93c5fd;text-transform:uppercase;letter-spacing:.06em;margin-bottom:8px}
textarea,input,select{width:100%;box-sizing:border-box;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:9px;margin:4px 0;font-size:14px}
textarea{min-height:64px;resize:vertical}
input.sm,select.sm{width:auto;min-width:56px;padding:5px 7px;font-size:12px;margin:2px 3px 2px 0}
.row{display:flex;gap:8px;flex-wrap:wrap}
.row>div{flex:1;min-width:90px}
label.fl{font-size:12px;color:#94a3b8;display:block;margin-top:6px}
button{background:#1b2745;border:1px solid #2a3a63;color:#cbd5e1;border-radius:7px;padding:9px 12px;font-size:14px;margin:4px 6px 4px 0;min-height:40px}
button.go{background:#065f46;border-color:#059669;color:#d1fae5;font-weight:700}
button.play{border-color:#1d4ed8;color:#93c5fd}
button.danger{border-color:#7f1d1d;color:#f87171}
.chk{font-size:13px;color:#cbd5e1}
.chk input{width:auto;margin-right:6px}
.take{border:1px solid #2a3a63;border-radius:8px;padding:8px;margin:6px 0;background:#1b2745}
.take .nm{font-family:ui-monospace,monospace;font-size:11px;color:#64748b}
.take .mt{font-size:12px;color:#94a3b8;margin-top:3px}
.proj{border:1px solid #3b4a7a;border-radius:10px;padding:8px;margin:8px 0;background:#141d38}
.proj .ph{font-size:13px;font-weight:700;color:#c7d2fe;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}
.proj .ph .sub{font-weight:400;font-size:11px;color:#64748b}
.ver{font-size:10px;color:#34d399;border:1px solid #065f46;border-radius:8px;padding:1px 6px;margin-right:4px}
.mark{font-size:11px;color:#fbbf24;background:#2a1f14;border:1px solid #92400e;border-radius:6px;padding:2px 7px;margin:2px 4px 2px 0;display:inline-block}
.mkrow{margin-top:5px;border-top:1px dashed #2a3a63;padding-top:5px}
.snote{font-size:12px;color:#a5b4fc;background:#141d38;border:1px solid #3b4a7a;border-radius:8px;padding:8px;margin-top:6px;white-space:pre-wrap}
#status{font-size:13px;color:#fbbf24;min-height:20px;margin:6px 0}
#err{font-size:13px;color:#f87171;min-height:18px}
.audio{width:100%;margin-top:6px}
a.abtn{border:1px solid #2a3a63;color:#cbd5e1;border-radius:7px;padding:7px 11px;font-size:13px;margin:3px 4px 3px 0;display:inline-block;text-decoration:none}
* { scrollbar-width:thin; scrollbar-color:#33456b transparent; }
</style>
<div id=topbar><span class=dot id=dot></span><span class=brand>KK Composer</span><span class=dim>ACE-Step · kk-mac</span><a class=abtn href="/kanban" style="margin-left:auto">← board</a></div>
<div class=wrap>
<div class=card><div class=vt>① Brief — describe the video</div>
<label class=fl>Project name <span style="color:#64748b">(optional — groups takes into versioned project)</span></label>
<input id=pname placeholder="e.g. kk-travel-vlog-01">
<label class=fl>Vibe prompt — or tap 🎤 and describe it</label>
<textarea id=cp rows=3 placeholder="e.g. dark nocturnal techno, hypnotic rolling bass, 1990s UK progressive, instrumental"></textarea>
<button id=vbrief style="padding:6px 10px;font-size:13px" onclick="voiceBrief()">🎤 voice brief</button>
<div class=row>
<div><label class=fl>Genre</label><input id=bg placeholder="techno / lo-fi / pop…"></div>
<div><label class=fl>Mood</label><input id=bm placeholder="dark / dreamy / hype…"></div>
<div><label class=fl>Instrumentation</label><input id=bi placeholder="piano, 808s, strings…"></div>
<div><label class=fl>Reference vibe</label><input id=br placeholder="song/artist feel — style only"></div>
</div>
<label class=fl>Lyrics <span style="color:#64748b">(leave empty for instrumental)</span></label>
<textarea id=cl rows=3 placeholder="[Verse] … or empty"></textarea>
<div class=row>
<div><label class=fl>Duration (s)</label><select id=cd><option>30</option><option selected>60</option><option>120</option><option>180</option><option>300</option></select></div>
<div><label class=fl>BPM</label><input id=cb type=number placeholder="auto" min=30 max=300></div>
<div><label class=fl>Key</label><input id=ck placeholder="auto e.g. D minor"></div>
<div><label class=fl>Lang</label><select id=cv><option value="">auto</option><option value="en">en</option><option value="th">th</option></select></div>
</div>
<label class=chk style="display:block;margin-top:8px"><input type=checkbox id=cf> AI-enhance prompt + fill metadata (LM)</label>
<label class=chk><input type=checkbox id=ct> Deep mode — LM audio codes (slower, better)</label>
<div style="margin-top:10px"><button class=go id=genbtn onclick="generate()">✨ Generate</button> <button class=danger onclick="composeStop()">⏹ stop phone audio</button></div>
<div id=status></div><div id=err></div>
<div id=result></div>
</div>
<div class=card><div class=vt>② Inspiration — style note <span style="color:#64748b;text-transform:none">(references → descriptive note, never a copy)</span></div>
<label class=fl>Reference artists / tracks / vibes — one per line</label>
<textarea id=refs rows=3 placeholder="e.g. Underworld - Born Slippy (slowed)&#10;Nina Simone - feeling of&#10;lo-fi study beats"></textarea>
<div style="margin-top:6px"><button onclick="styleNote()">✨ make style note</button> <button id=useNoteBtn style="display:none" onclick="useNote()">＋ add note to prompt</button></div>
<div id=snote></div>
</div>
<div class=card><div class=vt>③ Takes & refine <button onclick="loadTakes()" style="float:right;font-size:12px;padding:4px 8px">refresh</button></div>
<div class=row style="margin-bottom:4px"><div><label class=fl>send take to vcast screen</label><select id=cscreen><option>loading…</option></select></div></div>
<div id=takes>loading…</div></div>
<div class=card><div class=vt>④ Produce — final mix</div>
<div class=row><div><label class=fl>project</label><select id=pmixproj onchange="mixProject()"><option value="">— pick project —</option></select></div></div>
<div id=mixtakes style="margin:6px 0"></div>
<label class=fl>Voiceover track <span style="color:#64748b">(music ducks under it — yt-voice-dub sidechain)</span></label>
<div class=row><div><select id=pvo onchange="voPicked()"><option value="">— pick saved voiceover —</option></select></div><div style="flex:0 0 auto"><input type=file id=pvofile accept="audio/*" style="display:none"><button onclick="document.getElementById('pvofile').click()" style="margin:0">⬆ upload vo</button></div></div>
<div id=vostate style="font-size:12px;color:#94a3b8"></div>
<label class=fl>Music level under voiceover: <b id=ducklbl>0.55</b></label>
<input id=pduck type=range min=0.1 max=1.0 step=0.05 value=0.55 oninput="ducklbl.textContent=this.value" style="padding:0">
<div style="margin-top:8px"><button class=go onclick="makeMix()">🎚 make final mix</button></div>
<div id=mixresult></div>
</div>
<div class=card><div class=vt>Final mixes</div><div id=finals>loading…</div></div>
<div class=card style="font-size:12px;color:#64748b">Backend: ACE-Step 1.5 (Apache-2.0) on kk-mac · provenance logged per take in ~/compose/provenance.jsonl + projects.json · generated audio stays on this phone — publish-to-Navidrome is the remaining produce step.</div>
</div>
<div id=mp class=vizp style="display:none">
<iframe id=mpf title="music" style="width:100%;height:72vh;border:0;border-radius:8px;background:#1a1a2e"></iframe>
</div>
<script>
const API=(location.pathname.indexOf("/apps/phoneapp")===0)?"/apps/phoneapp/api":"/api";
let TASK=null,POLL=null,REC=null,CHUNKS=[],LAST_NOTE=null,PROJ_DETAIL={},PROJ_SUM={};
async function j(u,m,b){const r=await fetch(API+u,{method:m||"GET",headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):null});return r.json()}
function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;")}
function briefObj(){return{genre:document.getElementById("bg").value.trim(),mood:document.getElementById("bm").value.trim(),instrumentation:document.getElementById("bi").value.trim(),reference_vibe:document.getElementById("br").value.trim(),vibe:document.getElementById("cp").value.trim().slice(0,300),bpm:+document.getElementById("cb").value||null,key_scale:document.getElementById("ck").value.trim()||null,length_s:+document.getElementById("cd").value||60}}
function projPayload(){const n=document.getElementById("pname").value.trim();if(!n)return{};const slug=n.toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,40);return{project_name:n,project:slug,brief:briefObj()}}
async function generate(){
 const b={prompt:document.getElementById("cp").value.trim(),lyrics:document.getElementById("cl").value,
  duration:+document.getElementById("cd").value||60,
  bpm:+document.getElementById("cb").value||null,
  key_scale:document.getElementById("ck").value.trim()||null,
  vocal_language:document.getElementById("cv").value||null,
  use_format:document.getElementById("cf").checked,
  thinking:document.getElementById("ct").checked};
 Object.assign(b,projPayload());
 if(LAST_NOTE&&LAST_NOTE.prompt_suffix)b.style_note=LAST_NOTE.prompt_suffix;
 if(!b.prompt)return alert("describe the vibe first");
 document.getElementById("genbtn").disabled=true;
 document.getElementById("err").textContent="";
 document.getElementById("status").textContent="submitting…";
 const r=await j("/compose","POST",b);
 if(!r.task_id){document.getElementById("err").textContent="error: "+JSON.stringify(r).slice(0,300);document.getElementById("genbtn").disabled=false;return}
 TASK=r.task_id;document.getElementById("status").textContent="task "+TASK.slice(0,8)+" queued — rendering on kk-mac…";
 poll();
}
async function poll(){
 if(!TASK)return;
 try{
  const r=await j("/compose_status?task_id="+TASK,"GET");
  if(r.failed){document.getElementById("status").textContent="";document.getElementById("err").textContent="failed: "+(r.error||"?");document.getElementById("genbtn").disabled=false;TASK=null;return}
  if(!r.done){document.getElementById("status").textContent="rendering… "+(r.stage||"")+" "+(r.progress!=null?Math.round(r.progress*100)+"%":"");POLL=setTimeout(poll,3000);return}
  document.getElementById("status").textContent="done — saved to phone"+(r.project?(" · project "+r.project):"");
  document.getElementById("genbtn").disabled=false;
  let h="";
  for(const f of (r.files||[])){
   h+='<div class=take><span class=nm>'+esc(f.name)+'</span> ('+(f.bytes/1048576).toFixed(1)+' MB)'+
    '<div class=mt>'+(r.metas?('bpm '+esc(r.metas.bpm||'?')+' · key '+esc(r.metas.keyscale||r.metas.key_scale||'?')+' · dur '+esc(r.metas.duration||'?')+'s · '):'')+
    'seed '+esc(r.seed||'?')+' · '+esc(r.dit_model||'')+'</div>'+
    '<audio class=audio controls preload=none src="'+API+'/compose_audio?name='+encodeURIComponent(f.name)+'"></audio>'+
    '<button class=play onclick="playTake(\\''+f.name+'\\')">▶ phone speaker</button>'+
    '<button class=play onclick="castTake(\\''+f.name+'\\')">📺 screen</button></div>';
  }
  document.getElementById("result").innerHTML=h;
  TASK=null;loadTakes();
 }catch(e){POLL=setTimeout(poll,5000)}
}
async function playTake(n){const r=await j("/compose_play","POST",{name:n});if(r.error)alert(JSON.stringify(r).slice(0,200))}
async function composeStop(){await j("/compose_play","POST",{stop:true})}
async function loadScreens(){
 const r=await j("/compose_screens","GET");
 const sel=document.getElementById("cscreen");
 const ss=(r&&r.screens)||[];
 sel.innerHTML=ss.length?ss.map(s=>'<option value="'+s.screen+'">'+esc(s.label||("screen "+s.screen))+' · '+esc(s.state||s.lifecycle||"")+'</option>').join(""):'<option value="">no screens online</option>';
}
async function castTake(n){
 const s=document.getElementById("cscreen");
 if(!s||!s.value)return alert("no vcast screen online — pair one first");
 const r=await j("/compose_cast","POST",{name:n,screen:+s.value});
 if(r.error)alert("cast failed: "+JSON.stringify(r).slice(0,200));
 else alert("sent to screen "+r.screen+(r.delivered?" ("+r.delivered+" delivered)":""));
}
async function voiceBrief(){
 const vb=document.getElementById("vbrief");
 if(REC&&REC.state==="recording"){REC.stop();return}
 try{
  const st=await navigator.mediaDevices.getUserMedia({audio:true});
  CHUNKS=[];REC=new MediaRecorder(st);
  REC.ondataavailable=e=>{if(e.data.size)CHUNKS.push(e.data)};
  REC.onstop=async()=>{
   st.getTracks().forEach(t=>t.stop());vb.textContent="🎤 voice brief";
   const blob=new Blob(CHUNKS,{type:"audio/webm"});
   vb.textContent="…transcribing";
   const buf=await blob.arrayBuffer();const u8=new Uint8Array(buf);let bin="";
   for(let i=0;i<u8.length;i+=8192)bin+=String.fromCharCode.apply(null,u8.subarray(i,i+8192));
   const r=await j("/compose_voice_brief","POST",{audio_b64:btoa(bin),filename:"brief.webm"});
   vb.textContent="🎤 voice brief";
   if(r.text)document.getElementById("cp").value=(document.getElementById("cp").value+" "+r.text).trim();
   else alert("transcribe failed: "+JSON.stringify(r).slice(0,200));
  };
  REC.start();vb.textContent="■ stop";vb.style.background="#7f3a3a";
 }catch(e){alert("mic error: "+e)}
}
async function styleNote(){
 const refs=document.getElementById("refs").value;
 document.getElementById("snote").innerHTML='<span style="color:#64748b">thinking…</span>';
 const r=await j("/compose_style_note","POST",{text:document.getElementById("cp").value,brief:briefObj(),references:refs,project:document.getElementById("pname").value.trim().toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,40)||null});
 const n=r&&r.note;
 if(!n){document.getElementById("snote").innerHTML='<span style="color:#f87171">failed</span>';return}
 LAST_NOTE=n;
 let h='<b>style note</b> <span style="color:#64748b">('+esc(n.generated_by||"")+(n.llm_error?" · llm: "+esc(n.llm_error):"")+')</span><br>';
 for(const k of ["tempo_feel","key_feel","instrumentation","harmonic_feel","mood_arc","mix_notes"])
  if(n[k])h+='<b>'+esc(k.replace(/_/g," "))+':</b> '+esc(n[k])+'<br>';
 if(n.reference_descriptors&&n.reference_descriptors.length)h+='<b>refs:</b> '+esc(n.reference_descriptors.join(" · "))+'<br>';
 if(n.prompt_suffix)h+='<b>prompt:</b> '+esc(n.prompt_suffix);
 document.getElementById("snote").innerHTML=h;
 document.getElementById("useNoteBtn").style.display="inline-block";
}
function useNote(){if(LAST_NOTE&&LAST_NOTE.prompt_suffix){const c=document.getElementById("cp");c.value=(c.value?c.value+"; ":"")+LAST_NOTE.prompt_suffix;}}
function takeHtml(t,m,proj,verNo){
 const mt=m.metas||{};
 const marks=((PROJ_DETAIL[proj]||{}).marks||{})[t.name]||[];
 let h='<div class=take><span class=nm>'+(verNo?'v'+verNo+' · ':'')+esc(t.name)+'</span>'+
  '<div class=mt>'+(mt.bpm?'bpm '+esc(mt.bpm)+' · ':'')+(mt.keyscale||mt.key_scale?'key '+esc(mt.keyscale||mt.key_scale)+' · ':'')+(mt.duration?'dur '+esc(mt.duration)+'s':'')+'<br>'+esc((m.prompt||"").slice(0,90))+'</div>';
 for(const mk of marks)h+='<span class=mark>'+esc(mk.label)+' '+esc(mk.start)+'-'+esc(mk.end==null?"end":mk.end)+'s'+(mk.note?' — '+esc(mk.note):'')+'</span>';
 if(proj)h+='<div class=mkrow><input class=sm type=number placeholder="from s" id="ms-'+esc(t.name)+'" style="width:64px"><input class=sm type=number placeholder="to s" id="me-'+esc(t.name)+'" style="width:64px">'+
  '<select class=sm id="ml-'+esc(t.name)+'"><option value=idea>idea</option><option value=keep>keep</option><option value=too-busy>too busy</option><option value=wrong-mood>wrong mood</option><option value=fix>fix</option></select>'+
  '<input class=sm placeholder="note" id="mn-'+esc(t.name)+'" style="width:90px">'+
  '<button style="padding:4px 8px;font-size:12px" onclick="addMark(\\''+esc(proj)+'\\',\\''+esc(t.name)+'\\')">✎ mark</button>'+
  '<button style="padding:4px 8px;font-size:12px" onclick="repaintTake(\\''+esc(proj)+'\\',\\''+esc(t.name)+'\\')">🔁 repaint section</button></div>';
 h+='<audio class=audio controls preload=none src="'+API+'/compose_audio?name='+encodeURIComponent(t.name)+'"></audio>'+
  '<button class=play onclick="playTake(\\''+t.name+'\\')">▶ phone</button>'+
  '<button class=play onclick="castTake(\\''+t.name+'\\')">📺 screen</button></div>';
 return h;
}
async function addMark(proj,take){
 const g=id=>document.getElementById(id);
 const r=await j("/compose_mark","POST",{project:proj,take:take,start:+(g("ms-"+take).value||0),end:g("me-"+take).value===""?null:+g("me-"+take).value,label:g("ml-"+take).value,note:g("mn-"+take).value});
 if(r.error)alert(JSON.stringify(r).slice(0,200));else loadTakes();
}
async function repaintTake(proj,take){
 const marks=(((PROJ_DETAIL[proj]||{}).marks)||{})[take]||[];
 let st,en,note;
 if(marks.length){const m=marks[marks.length-1];st=m.start;en=m.end;note=m.note||(m.label||"fix this section")}
 else{const s=prompt("repaint section — start,end seconds and what to change (e.g. 10,20 make it sparser):");if(!s)return;const p=s.split(",");st=+p[0];en=p[1]?+p[1]:null;note=p.slice(2).join(",").trim()||"regenerate this section"}
 const r=await j("/compose","POST",{prompt:note,repaint:{name:take,start:st,end:en,note:note},project:proj});
 if(!r.task_id){alert("repaint failed: "+JSON.stringify(r).slice(0,300));return}
 TASK=r.task_id;document.getElementById("status").textContent="repaint task "+TASK.slice(0,8)+" queued…";poll();
}
async function addLayer(proj){
 const d=prompt("layer description — a new stem/layer to generate and mix later (e.g. soft felt piano motif, sparse)");
 if(!d)return;
 const r=await j("/compose","POST",{prompt:d,lyrics:"[Instrumental]",layer:true,project:proj,duration:+document.getElementById("cd").value||60});
 if(!r.task_id){alert("layer failed: "+JSON.stringify(r).slice(0,300));return}
 TASK=r.task_id;document.getElementById("status").textContent="layer task "+TASK.slice(0,8)+" queued…";poll();
}
async function loadTakes(){
 const r=await j("/compose_list","GET");
 PROJ_DETAIL=(r&&r.project_detail)||{};PROJ_SUM=(r&&r.projects)||{};
 const takes=(r&&r.takes)||[];const prov=(r&&r.provenance_tail)||[];const finals=(r&&r.finals)||[];
 let h="";
 const metaByName={};for(const p of prov)metaByName[p.file]=p;
 const assigned={};
 for(const slug of Object.keys(PROJ_DETAIL).sort((a,b)=>(PROJ_DETAIL[b].created||0)-(PROJ_DETAIL[a].created||0))){
  const p=PROJ_DETAIL[slug];
  const ptakes=(p.takes||[]).map(n=>({name:n})).concat((p.layers||[]).map(n=>({name:n,layer:true})));
  if(!ptakes.length)continue;
  const b=p.brief||{};
  h+='<div class=proj><div class=ph>🎼 '+esc(p.name||slug)+' <span class=sub>'+esc(slug)+' · '+ptakes.length+' take'+(ptakes.length>1?'s':'')+(p.style_note||p.style_note_text?' · ✨style-note':'')+'</span>'+
   '<button style="float:right;padding:3px 8px;font-size:11px" onclick="addLayer(\\''+esc(slug)+'\\')">+ layer</button></div>';
  if(b.genre||b.mood||b.instrumentation)h+='<div class=mt style="font-size:11px;color:#64748b">'+[b.genre,b.mood,b.instrumentation,b.reference_vibe].filter(Boolean).map(esc).join(' · ')+'</div>';
  if(p.style_note_text)h+='<div class=snote>'+esc(String(p.style_note_text).slice(0,300))+'</div>';
  ptakes.forEach((t,i)=>{const m=metaByName[t.name]||{};h+=takeHtml({name:t.name,layer:t.layer},m,slug,i+1)});
  for(const t of ptakes)assigned[t.name]=1;
  h+='</div>';
 }
 for(const t of takes){if(assigned[t.name])continue;const m=metaByName[t.name]||{};h+=takeHtml(t,m,null,0)}
 document.getElementById("takes").innerHTML=h||'<div style="color:#64748b;font-style:italic">no takes yet</div>';
 let fh="";
 for(const f of finals){
  fh+='<div class=take><span class=nm>'+esc(f.name)+'</span> ('+(f.bytes/1048576).toFixed(1)+' MB)'+
   '<audio class=audio controls preload=none src="'+API+'/compose_audio?name='+encodeURIComponent(f.name)+'"></audio>'+
   '<button class=play onclick="playTake(\\''+f.name+'\\')">▶ phone</button>'+
   '<button class=play onclick="castTake(\\''+f.name+'\\')">📺 screen</button></div>';
 }
 document.getElementById("finals").innerHTML=fh||'<div style="color:#64748b;font-style:italic">no final mixes yet</div>';
 const sel=document.getElementById("pmixproj");
 const cur=sel.value;
 sel.innerHTML='<option value="">— pick project —</option>'+Object.keys(PROJ_SUM).map(s=>'<option value="'+esc(s)+'"'+(s===cur?' selected':'')+'>'+esc((PROJ_DETAIL[s]||{}).name||s)+'</option>').join("");
 if(cur)mixProject();
}
async function mixProject(){
 const slug=document.getElementById("pmixproj").value;const el=document.getElementById("mixtakes");
 if(!slug){el.innerHTML="";return}
 const p=PROJ_DETAIL[slug]||{};
 const all=(p.takes||[]).concat(p.layers||[]);
 el.innerHTML=all.length?all.map(n=>'<label class=chk><input type=checkbox class=mixin checked value="'+esc(n)+'"> '+esc(n)+'</label>').join(""):'<span style="color:#64748b;font-size:12px">no takes yet</span>';
}
async function voPicked(){
 const n=document.getElementById("pvo").value;
 document.getElementById("vostate").textContent=n?("voiceover: "+n):"";
}
async function loadVOs(){
 const r=await j("/compose_voiceovers","GET");
 const sel=document.getElementById("pvo");
 const vs=(r&&r.voiceovers)||[];
 sel.innerHTML='<option value="">— pick saved voiceover —</option>'+vs.map(v=>'<option value="'+esc(v.name)+'">'+esc(v.name)+' ('+(v.bytes/1048576).toFixed(1)+' MB)</option>').join("");
}
document.getElementById("pvofile").addEventListener("change",async e=>{
 const f=e.target.files[0];e.target.value="";if(!f)return;
 document.getElementById("vostate").textContent="uploading "+f.name+"…";
 const rd=new FileReader();
 rd.onload=async()=>{
  const b64=String(rd.result).split(",")[1];
  const r=await j("/compose_voiceover","POST",{audio_b64:b64,filename:f.name,mime:f.type||""});
  if(r.error){document.getElementById("vostate").textContent="upload failed: "+JSON.stringify(r).slice(0,200);return}
  document.getElementById("vostate").textContent="voiceover saved: "+r.name;
  await loadVOs();
  const sel=document.getElementById("pvo");
  for(const o of sel.options)if(o.value===r.name){sel.value=r.name;break}
  voPicked();
 };
 rd.readAsDataURL(f);
});
async function makeMix(){
 const slug=document.getElementById("pmixproj").value;
 if(!slug)return alert("pick a project first");
 const takes=[...document.querySelectorAll(".mixin:checked")].map(c=>c.value);
 if(!takes.length)return alert("select at least one take/layer");
 const vo=document.getElementById("pvo").value||null;
 const b={project:slug,takes:takes,voiceover:vo,duck:+document.getElementById("pduck").value||0.55};
 document.getElementById("mixresult").innerHTML='<span style="color:#fbbf24">mixing on phone…</span>';
 const r=await j("/compose_mix","POST",b);
 if(r.error){document.getElementById("mixresult").innerHTML='<span style="color:#f87171">mix failed: '+esc(JSON.stringify(r).slice(0,300))+'</span>';return}
 document.getElementById("mixresult").innerHTML='<div class=take><span class=nm>'+esc(r.name)+'</span> ('+(r.bytes/1048576).toFixed(1)+' MB)'+
  '<div class=mt>'+(r.voiceover?'ducked under '+esc(r.voiceover)+' · ':'')+'music level '+esc(r.duck)+' · inputs '+r.inputs.length+'</div>'+
  '<audio class=audio controls preload=none src="'+API+'/compose_audio?name='+encodeURIComponent(r.name)+'"></audio>'+
  '<button class=play onclick="playTake(\\''+r.name+'\\')">▶ phone</button>'+
  '<button class=play onclick="castTake(\\''+r.name+'\\')">📺 screen</button></div>';
 loadTakes();
}
loadTakes();loadScreens();loadVOs();
document.getElementById("dot").style.background="#34d399";
</script>"""

NEEDS_YOU_HTML = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>Needs Tony</title><style>
html{font-size:16px}
body{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#1a1a2e;color:#e2e8f0}
#topbar{background:#16213e;border-bottom:1px solid #334155;padding:8px 10px;display:flex;align-items:center;gap:8px;position:sticky;top:0;z-index:5}
#topbar .dot{width:8px;height:8px;border-radius:50%;background:#34d399;flex:0 0 auto}
#topbar .brand{font-weight:700;font-size:15px;color:#f1f5f9}
#topbar .dim{color:#64748b;font-size:12px}
#topbar .ts{margin-left:auto;font-size:11px;color:#64748b}
#nycount{padding:8px 10px 0;font-size:13px;color:#fbbf24}
#nylist{padding:8px}
.ny{border-radius:10px;padding:9px 10px;margin-bottom:8px;font-size:13px}
.ny.req{border:1px solid #92400e;background:#2a1f14}
.ny.ask{border:1px solid #92400e;background:#2a1f14}
.ny.wait{border:1px solid #1e3a5f;background:#14263c}
.ny.stale{border:1px solid #4c1d95;background:#1e1633}
.ny.claim{border:1px solid #334155;background:#1b2745}
.ny.fail{border:1px solid #7f1d1d;background:#2a1414}
.ny .hd{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.ny .tbtn{background:none;border:none;color:#7dd3fc;font-size:13px;font-weight:600;cursor:pointer;padding:0;margin:0;text-align:left}
.ny .sub{color:#64748b;font-size:11px}
.ny .why{color:#bae6fd;font-size:12px;margin-top:4px}
.ny .next{color:#94a3b8;font-size:11px;margin-top:2px}
.ny .res{color:#94a3b8;font-size:12px;margin-top:4px;max-height:80px;overflow-y:auto}
button{background:#1b2745;border:1px solid #2a3a63;color:#cbd5e1;border-radius:7px;padding:7px 11px;font-size:13px;margin:3px 4px 3px 0;min-height:36px}
button.opt{border-color:#92400e;color:#fbbf24}
button.sug{border-color:#065f46;color:#34d399;font-weight:600}
button.act{border-color:#1d4ed8;color:#93c5fd}
button.danger{border-color:#7f1d1d;color:#f87171}
button.ok{border-color:#065f46;color:#34d399}
.tag{font-size:10px;padding:1px 6px;border-radius:8px;background:#263356;color:#93c5fd;white-space:nowrap}
input{width:100%;box-sizing:border-box;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:9px;margin:4px 0;font-size:14px}
.row{display:flex;gap:6px;align-items:center}
.row input{flex:1;margin:0}
.empty{color:#64748b;font-style:italic;text-align:center;padding:40px 10px}
* { scrollbar-width:thin; scrollbar-color:#33456b transparent; }
</style>
<div id=topbar><span class=dot id=dot></span><span class=brand>Needs Tony</span><span class=dim>decisions</span><span class=ts id=ts></span></div>
<div id=nycount></div>
<div id=nylist>loading…</div>
<script>
const API=(location.pathname.indexOf("/apps/phoneapp")===0)?"/apps/phoneapp/api":"/api";
let SIG=null;
const esc=s=>String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
async function j(u,m,b){const r=await fetch(API+u,{method:m||"GET",headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):null});return r.json()}
function optLabel(o){return (o&&typeof o==="object")?(o.label||o.d||o.id||o.v||""):o}
function optVal(o){if(typeof o==="string")return o;const k=(o&&typeof o==="object")?(o.id||o.v):o;return k?k+" — "+(o.label||o.d||""):(o&&o.label||o&&o.d||"")}
function actBtns(it){
 const a=it.action||{},st=a.status||"idle",id=it.card.id,col=it.card.column||"backlog";
 const B="act text-xs";
 let h="";
 if(st==="queued")h+='<button class="'+B+' danger" data-id="'+esc(id)+'" data-do="hold">⏳ queued — cancel</button> ';
 else if(["running","claimed","starting","verifying"].includes(st))h+='<span class=tag>⚙ '+esc(st)+(a.task_id?" "+esc(String(a.task_id).slice(0,20)):"")+'</span> ';
 else if(st==="done")h+='<button class="'+B+' ok" data-id="'+esc(id)+'" data-do="close">✔ Close</button> <button class="'+B+'" data-id="'+esc(id)+'" data-do="retry">↺ retry</button> ';
 else if(["failed","error","stalled"].includes(st))h+='<button class="'+B+' danger" data-id="'+esc(id)+'" data-do="retry">↺ Retry</button> ';
 else if(a.type)h+='<button class="'+B+' act" data-id="'+esc(id)+'" data-do="queue">'+esc(a.button||"▶ Start")+'</button> ';
 else if(!["doing","done","verified","review"].includes(col))h+='<button class="'+B+' act" data-id="'+esc(id)+'" data-do="queue">▶ Queue</button> ';
 return h;
}
function head(it){const c=it.card;return '<button class=tbtn data-id="'+esc(c.id)+'">'+esc(c.title||c.id)+'</button><span class=sub>'+esc(c.ref||c.id)+' · '+esc(c.column||'backlog')+'</span>'}
function reqHtml(it){
 const r=it.request||{},opts=r.options||[],sug=r.suggested||"";
 let h='<div class="ny ask"><div class=hd>'+head(it)+'</div><div class=why>❓ '+esc(r.ask||"")+'</div>';
 h+='<div class=row style="flex-wrap:wrap">';
 for(const o of opts){const lbl=optLabel(o),val=optVal(o);const s=sug&&(sug===val||sug===lbl||(typeof o!=="string"&&(sug===o.id||sug===o.v)));h+='<button class="opt'+(s?" sug":"")+'" data-rq="'+esc(r.id||"")+'" data-id="'+esc(it.card.id)+'" data-val="'+esc(val)+'">'+(s?"★ ":"")+esc(lbl)+'</button>'}
 if(!opts.length)h+='<input data-rq="'+esc(r.id||"")+'" data-id="'+esc(it.card.id)+'" placeholder="your answer…">';
 h+='<button class=act data-rq="'+esc(r.id||"")+'" data-id="'+esc(it.card.id)+'">↵</button></div>';
 if(opts.length)h+='<div class=row><input data-rq="'+esc(r.id||"")+'" data-id="'+esc(it.card.id)+'" placeholder="other…"><button class=act data-rq="'+esc(r.id||"")+'" data-id="'+esc(it.card.id)+'">Answer</button></div>';
 h+='<div style="margin-top:4px">'+actBtns(it)+'</div></div>';
 return h;
}
function askHtml(it){
 const a=it.ask||{},opts=a.options||[],sug=a.suggested||"";
 const isSug=o=>sug&&(sug===optLabel(o)||(typeof o!=="string"&&(sug===o.id||sug===o.v||sug===optVal(o))));
 let h='<div class="ny ask"><div class=hd>'+head(it)+'</div><div class=why>❓ '+esc(a.question||a.ask||"")+'</div><div class=row style="flex-wrap:wrap">';
 opts.forEach((o,i)=>{h+='<button class="opt'+(isSug(o)?" sug":"")+'" data-opt="'+i+'" data-id="'+esc(it.card.id)+'">'+(isSug(o)?"★ ":"")+esc(optLabel(o))+'</button>'});
 h+='</div><div class=row><input class=askin data-id="'+esc(it.card.id)+'" placeholder="other…"><button class=act data-ask="1" data-id="'+esc(it.card.id)+'">↵</button></div>';
 h+='<div style="margin-top:4px">'+actBtns(it)+'</div></div>';
 return h;
}
function itemHtml(it){
 const c=it.card,btns=actBtns(it);
 if(it.kind==="request")return reqHtml(it);
 if(it.kind==="ask")return askHtml(it);
 if(it.kind==="wait"){
  const w=it.wait||{};
  const act=w.dispatchable?'<button class="act act" data-id="'+esc(c.id)+'" data-do="queue">▶ queue it</button>':'<span class=sub>'+(w.kind==="triage"?"no action armed — spec one or triage manually":"not runner-dispatchable")+'</span>';
  return '<div class="ny wait"><div class=hd>'+head(it)+'<span class=sub>owner: '+esc(w.owner||"")+'</span>'+act+'</div>'+
   '<div class=why>⏸ '+esc(w.reason||"")+'</div><div class=next>next: '+esc(w.next||"")+'</div></div>';
 }
 if(it.kind==="stale-review")
  return '<div class="ny stale"><div class=hd>'+head(it)+'<span class=tag>in review '+esc(it.stale_hours)+"h — no verification</span></div>"+
   '<div style="margin-top:4px"><button class="ok act" data-id="'+esc(c.id)+'" data-vfy="1">✔ verify</button> '+btns+'</div></div>';
 if(it.kind==="stale-claim")
  return '<div class="ny claim"><div class=hd>'+head(it)+'<span class=tag>claim '+esc(it.stale_hours)+"h old — reclaimable</span></div>"+
   '<div style="margin-top:4px">'+btns+'</div></div>';
 if(it.kind==="failed"){
  const a=it.action||{},res=a.result||a.last_failure||"";
  return '<div class="ny fail"><div class=hd>'+head(it)+'<span class=tag>dispatch '+esc(a.status||"failed")+'</span></div>'+btns+
   (res?'<div class=res>'+esc(String(res).slice(0,200))+'</div>':"")+'</div>';
 }
 return "";
}
async function load(){
 try{
  const d=await j("/board/needs-you");
  const items=(d&&d.items)||[];
  document.getElementById("nycount").textContent=items.length?(items.length+" thing"+(items.length===1?"":"s")+" need you"):"";
  const html=items.length?items.map(itemHtml).join(""):'<div class=empty>✓ no pending decisions</div>';
  if(html!==SIG){SIG=html;document.getElementById("nylist").innerHTML=html}
  document.getElementById("dot").style.background="#34d399";
  document.getElementById("ts").textContent=new Date().toLocaleTimeString();
 }catch(e){document.getElementById("dot").style.background="#f87171"}
}
document.getElementById("nylist").addEventListener("click",async e=>{
 const b=e.target.closest("button");if(!b)return;
 const id=b.dataset.id;
 try{
  if(b.classList.contains("tbtn")){location.href="/kanban#"+encodeURIComponent(id);return}
  if(b.dataset.rq){
   if(b.classList.contains("opt")){
    const r=await j("/respond","POST",{id,request_id:b.dataset.rq,answer:b.dataset.val,from:"tony"});alert(JSON.stringify(r).slice(0,300))
   }else{
    const inp=b.parentElement.querySelector('input[data-rq="'+b.dataset.rq+'"]');
    const v=inp&&inp.value.trim();if(!v)return;
    const r=await j("/respond","POST",{id,request_id:b.dataset.rq,answer:v,from:"tony"});alert(JSON.stringify(r).slice(0,300))
   }
  }else if(b.dataset.opt!==undefined){
   const r=await j("/respond","POST",{id,option:+b.dataset.opt,from:"tony"});alert(JSON.stringify(r).slice(0,300))
  }else if(b.dataset.ask){
   const inp=b.parentElement.querySelector(".askin");
   const v=inp&&inp.value.trim();if(!v)return;
   const r=await j("/respond","POST",{id,text:v,from:"tony"});alert(JSON.stringify(r).slice(0,300))
  }else if(b.dataset.do){
   const r=await j("/action","POST",{id,do:b.dataset.do});alert(JSON.stringify(r).slice(0,300))
  }else if(b.dataset.vfy){
   const r=await j("/comment","POST",{id,from:"tony",text:"verified"});alert(JSON.stringify(r).slice(0,300))
  }
 }catch(err){alert("error: "+err)}
 load();
});
// free-text ask "other" + request answer button share the ↵ button: handle via input sibling
document.getElementById("nylist").addEventListener("keydown",async e=>{
 if(e.key!=="Enter"||e.target.tagName!=="INPUT")return;
 const inp=e.target,id=inp.dataset.id,v=inp.value.trim();if(!v)return;
 try{
  if(inp.dataset.rq){const r=await j("/respond","POST",{id,request_id:inp.dataset.rq,answer:v,from:"tony"});alert(JSON.stringify(r).slice(0,300))}
  else if(inp.classList.contains("askin")){const r=await j("/respond","POST",{id,text:v,from:"tony"});alert(JSON.stringify(r).slice(0,300))}
 }catch(err){alert("error: "+err)}
 load();
});
load();setInterval(load,10000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)load()});
</script>"""

KANBAN_HTML = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>Chaba PWA</title><link rel="manifest" href="manifest.json"><meta name="theme-color" content="#00080c"><link rel="icon" href="icon-192.png"><link rel="apple-touch-icon" href="icon-192.png"><style>
html{font-size:16px}
body{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#1a1a2e;color:#e2e8f0}
#topbar{background:#16213e;border-bottom:1px solid #334155;padding:8px 10px;display:flex;align-items:center;gap:8px;position:sticky;top:0;z-index:5}
#topbar .dot{width:8px;height:8px;border-radius:50%;background:#34d399;flex:0 0 auto}
#topbar .brand{font-weight:700;font-size:15px;color:#f1f5f9}
#topbar .dim{color:#64748b;font-size:12px}
#topbar .ts{margin-left:auto;font-size:11px;color:#64748b}
.cols{display:flex;gap:8px;overflow-x:auto;padding:8px;align-items:flex-start}
.col{flex:0 0 230px;min-width:230px;max-width:280px;background:#141c33;border:1px solid #232f52;border-radius:10px;display:flex;flex-direction:column;max-height:calc(100vh - 150px)}
.col h2{font-size:12px;font-weight:600;letter-spacing:.3px;color:#cbd5e1;margin:0;padding:8px 10px 4px;display:flex;align-items:center;text-transform:capitalize}
.col h2 small{margin-left:auto;font-size:10px;font-weight:600;background:#263356;color:#93c5fd;border-radius:8px;padding:1px 7px}
.col-list{flex:1;min-height:0;overflow-y:auto;padding:0 6px 6px}
.card{cursor:pointer;border:1px solid #2a3a63;border-radius:7px;background:#1b2745;padding:6px 8px;margin-bottom:4px;font-size:13px;color:#cbd5e1}
.card:hover{background:#22315a}
.card .ttl{font-size:13px;line-height:1.35;color:#e2e8f0}
.card .meta{display:flex;align-items:center;gap:6px;margin-top:3px;flex-wrap:wrap}
.card .cid{font-size:10px;color:#64748b;font-family:ui-monospace,monospace}
.tag{font-size:10px;padding:1px 5px;border-radius:4px;background:#263356;color:#93c5fd;white-space:nowrap}
#detail{background:#16213e;border:1px solid #232f52;border-radius:10px;padding:12px;margin:8px;font-size:13px;display:none;white-space:pre-wrap}
#detail h3{color:#93c5fd;font-size:11px;text-transform:uppercase;letter-spacing:.06em;margin:14px 0 6px}
.req{background:#1b2745;border-left:3px solid #fbbf24;padding:8px;margin:8px 0;border-radius:6px}
.comms{color:#94a3b8;font-size:12px;max-height:200px;overflow-y:auto}
.err{color:#f87171}
button{background:#1b2745;border:1px solid #2a3a63;color:#cbd5e1;border-radius:7px;padding:7px 11px;font-size:13px;margin:3px 4px 3px 0;min-height:36px}
button.opt{border-color:#065f46;color:#34d399}button.act{border-color:#92400e;color:#fbbf24}button.danger{border-color:#7f1d1d;color:#f87171}
a.abtn{border:1px solid #2a3a63;color:#cbd5e1;border-radius:7px;padding:7px 11px;font-size:13px;margin:3px 4px 3px 0;display:inline-block;text-decoration:none}
input,textarea{width:100%;box-sizing:border-box;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:9px;margin:4px 0;font-size:14px}
.vizp{background:#16213e;border:1px solid #232f52;border-radius:10px;padding:10px;margin:8px}
.vizp .vt{font-size:11px;color:#93c5fd;text-transform:uppercase;letter-spacing:.06em;margin-bottom:6px}
* { scrollbar-width:thin; scrollbar-color:#33456b transparent; }
</style>
<div id=topbar><span class=dot></span><span class=brand>Chaba PWA</span><span class=dim>kanban</span><span class=ts id=ts></span></div>
<div class=cols id=board>loading…</div>
<div id=detail></div>
<div style="margin:8px"><button onclick="quickcap()">＋ Capture</button> <button id=vbtn onclick="voice()">🎤 Voice</button> <button onclick="document.getElementById('vfile').click()">👁 Vision</button> <button onclick="newscard()">📰 News</button> <button onclick="vizpanel()">📺 Viz</button> <button onclick="musicpanel()">🎵 Music</button> <button onclick="remotepanel()">🖥 Remote</button> <a class=abtn href="/needs-you">🗳 Needs You</a> <a class=abtn href="https://idc03.taila0626a.ts.net/apps/ha/ada-tony/" target="_blank" rel="noopener">🗣 Ada</a> <a class=abtn href="https://tony-dell.taila0626a.ts.net/apps/ada/" target="_blank" rel="noopener">🧭 Hub</a> <a class=abtn href="https://musics.surf-thailand.com/viz/" target="_blank" rel="noopener">🎵 KK Music</a> <a class=abtn href="/compose">🎼 Compose</a> <a class=abtn href="https://photos.surf-thailand.com/" target="_blank" rel="noopener">📷 Photos</a> <input type=file id=vfile accept="image/*" capture="environment" style="display:none"> <b>Quick comment</b><input id=cid placeholder="card id e.g. OPS-1234"><textarea id=ctext rows=2 placeholder="comment text"></textarea><button onclick="comment()">Post comment</button><button onclick="inbox()">→ Focus inbox</button></div>
<div id=vizp class=vizp style="display:none">
<div class=vt>Send to screens <span id=viznow class=tag></span></div>
<input id=vsrc list=vl placeholder="/apps/viz/samples/x.mp3 · /apps/yt-cache/viz/x.mp4 · nd://playlist/KK Favorites">
<datalist id=vl><option value="/apps/viz/samples/kk-test-lofi-30s.mp3"><option value="/apps/viz/samples/kk-underworld.mp3"><option value="/apps/viz/samples/kk-mix1-neonhymn.mp3"><option value="/apps/yt-cache/viz/kk-underworld-waves-spectrum.mp4"><option value="nd://latest"><option value="nd://playlist/KK Favorites"><option value="nd://search/night drive"></datalist>
<select id=vtheme><option value="">theme: keep</option><option>bars</option><option>wave</option><option>spectrum</option><option>orb</option><option>matrix</option></select>
<select id=vpreset><option value="">preset: none</option><option>samples</option><option>latest</option><option>kk-favorites</option><option>night-drive</option><option>golden-hour</option><option>pressure</option><option>slow-light</option><option>strange</option><option>world-echoes</option></select>
<label style="font-size:13px"><input type=checkbox id=voviz checked style="width:auto"> viz overlay</label>
<button onclick="vizsend()">Send ▶</button> <button onclick="vizphone()">▶ Phone</button> <button onclick="vizaction('play')">⏵</button> <button onclick="vizaction('next')">⏭</button> <button onclick="vizaction('prev')">⏮</button> <button onclick="vizaction('stop')">⏹ scr</button> <button onclick="vizstop()">⏹ ph</button> <button onclick="viznowfetch()">refresh</button>
</div>
<div id=rp class=vizp style="display:none">
<div class=vt>Remote desktop — Guacamole (tony-dell)</div>
<iframe id=rpf title="remote desktop" style="width:100%;height:70vh;border:0;border-radius:8px;background:#000"></iframe>
</div>
<script>
const API=(location.pathname.indexOf("/apps/phoneapp")===0)?"/apps/phoneapp/api":"/api";let CUR=null;
async function j(u,m,b){const r=await fetch(API+u,{method:m||"GET",headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):null});return r.json()}
async function load(){
 const cols=["backlog","doing","queued","review"];
 let h="";
 for(const c of cols){
  const d=await j(`/cards?column=${c}&summary=1`);
  h+=`<div class=col><h2>${c} <small>${(d.cards||[]).length}</small></h2><div class=col-list>`;
  for(const k of (d.cards||[]).slice(0,30))
   h+=`<div class=card data-id="${k.id}" onclick="show('${k.id}')"><div class=ttl>${k.title||k.id}</div><div class=meta><span class=cid>${k.id}</span>${k.action_status?`<span class=tag>${k.action_status}</span>`:""}</div></div>`;
  h+="</div></div>";
 }
 document.getElementById("board").innerHTML=h;
 document.getElementById("ts").textContent=new Date().toLocaleTimeString();
}
function esc(s){return (s||"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;")}
function optLabel(o){return (o&&typeof o==="object")?(o.label||o.id||JSON.stringify(o)):o}
function optVal(o){return (o&&typeof o==="object")?(o.id||o.label||""):o}
async function respond(id,request_id,answer){
 if(answer===null)return;
 const body={id,from:"tony",answer}; if(request_id)body.request_id=request_id;
 const r=await j("/respond","POST",body); alert(JSON.stringify(r).slice(0,300)); if(CUR===id)show(id); load();
}
async function act(id,doit,col){
 const body={id,do:doit}; if(col)body.column=col;
 const r=await j("/action","POST",body); alert(JSON.stringify(r).slice(0,300)); if(CUR===id)show(id); load();
}
async function show(id){
 CUR=id;
 const d=await j(`/card/${id}`);
 const c=d.card||{};
 const el=document.getElementById("detail");el.style.display="block";
 let h="<b>"+esc(id)+"</b> <span class=tag>"+esc(c.priority||"")+"</span>\\n";
 h+="column: "+esc(c.column||"?")+" · updated: "+esc(c.updated||"")+"\\n\\n"+esc(c.title||"")+"\\n\\n";
 if(c.action&&c.action.status)h+="<span class=tag>action: "+esc(c.action.status)+"</span>\\n";
 const reqs=(c.requests||[]).filter(r=>r.status==="open"||!r.status);
 if(reqs.length){h+="<h3>Requests</h3>";for(const r of reqs){
  const sug=r.suggested?(typeof r.suggested==="object"?(r.suggested.label||r.suggested.id):r.suggested):"";
  h+='<div class=req><b>'+esc(r.id||"")+"</b> "+esc(r.ask||"")+(sug?" <span class=tag>★ "+esc(sug)+"</span>":"")+"<br>";
  for(const o of (r.options||[]))h+='<button class=opt data-act="respond" data-rid="'+esc(r.id||"")+'" data-ans="'+esc(String(optVal(o)))+'">'+esc(optLabel(o))+"</button>";
  h+='<button data-act="respondfree" data-rid="'+esc(r.id||"")+'">✎ other</button></div>';
 }}
 if(c.ask&&c.ask.status!=="answered"&&c.ask.status!=="closed"&&(c.ask.options||[]).length){
  h+="<h3>Ask</h3><div class=req>"+esc(c.ask.question||c.ask.ask||"Question")+"<br>";
  (c.ask.options||[]).forEach((o,i)=>{h+='<button class=opt data-act="askopt" data-i="'+i+'">'+esc(optLabel(o))+"</button>"});
  h+"</div>";
 }
 h+="<h3>Move</h3>";
 for(const col of ["backlog","doing","queued","review"])
  h+='<button class=act data-act="move" data-col="'+col+'">→'+col+"</button>";
 h+='<button class=danger data-act="close">close</button>';
 h+='<button data-act="hold">hold</button>';
 h+="<h3>Attach</h3><input type=file id=af accept='image/*,video/*' capture='environment' style='display:none'><button data-act='attach'>📷 camera</button> <input type=file id=afm accept='image/*,video/*,application/pdf,.heic,.heif' style='display:none'><button data-act='attachm'>🖼 media</button> <span id=amsg></span>";
 h+="<h3>Capture</h3><button onclick='voice()'>🎤 Voice note</button> <button onclick='document.getElementById(\"vfile\").click()'>👁 Vision</button> <textarea id=dtext rows=2 placeholder='comment on this card'></textarea><button onclick='dcomment()'>Post comment</button>";
 h+="<h3>Spec</h3>"+esc((c.spec||"").slice(0,1200));
 const comms=(c.comms||[]).slice(-8);
 if(comms.length){h+="<h3>Recent comms</h3><div class=comms>";for(const m of comms)h+="· "+esc((m.at||"")+" "+(m.from||"")+": "+(m.text||"")).slice(0,200)+"<br>";h+="</div>"}
 el.innerHTML=h;
 document.getElementById("cid").value=id;
}
document.getElementById("detail").addEventListener("change",e=>{
 if(e.target.id!=="af"&&e.target.id!=="afm")return;
 const f=e.target.files[0];e.target.value="";if(!f||!CUR)return;
 const msg=document.getElementById("amsg");msg.textContent="uploading "+f.name+"…";
 const rd=new FileReader();rd.onload=()=>{const b64=String(rd.result).split(",")[1];j("/attach","POST",{id:CUR,filename:f.name,payload:b64,from:"tony"}).then(r=>{msg.textContent=JSON.stringify(r).slice(0,200);show(CUR);load()})};rd.readAsDataURL(f);
});
document.getElementById("detail").addEventListener("click",e=>{
 const b=e.target.closest("button[data-act]");if(!b||!CUR)return;
 const act_=b.dataset.act,rid=b.dataset.rid;
 if(act_==="respond")respond(CUR,rid,b.dataset.ans);
 else if(act_==="respondfree"){const a=prompt("Custom answer");if(a)respond(CUR,rid,a)}
 else if(act_==="askopt"){j("/respond","POST",{id:CUR,option:+b.dataset.i,from:"tony"}).then(r=>{alert(JSON.stringify(r).slice(0,300));show(CUR);load()})}
 else if(act_==="move")act(CUR,"move",b.dataset.col);
 else if(act_==="close"){if(confirm("close "+CUR+"?"))act(CUR,"close")}
 else if(act_==="hold"){if(confirm("hold "+CUR+"?"))act(CUR,"hold")}
 else if(act_==="attach"||act_==="attachm"){const inp=document.getElementById(act_==="attach"?"af":"afm");inp.click()}
});
async function newscard(){const t=prompt("News card — title / location / topic");if(!t)return;const r=await j("/newcard","POST",{title:"field: "+t,column:"doing",tags:["news","field"],from:"tony"});alert(JSON.stringify(r).slice(0,300));const id=(r&& (r.id||r.card||r.slug))||null;if(id&&typeof id==="string")show(id);load()}
async function dcomment(){const t=document.getElementById("dtext").value.trim();if(!t||!CUR)return alert("need text");const r=await j("/comment","POST",{id:CUR,from:"tony",text:t});alert(JSON.stringify(r).slice(0,300));show(CUR);load()}
async function comment(){const id=document.getElementById("cid").value.trim(),t=document.getElementById("ctext").value.trim();if(!id||!t)return alert("need id+text");const r=await j("/comment","POST",{id,from:"tony",text:t});alert(JSON.stringify(r).slice(0,300));load()}
async function inbox(){const t=document.getElementById("ctext").value.trim();if(!t)return alert("need text");const r=await j("/inbox","POST",{text:t,owner:"tony"});alert(JSON.stringify(r).slice(0,300))}
async function quickcap(){const t=prompt("Quick capture → focus inbox");if(!t)return;const r=await j("/inbox","POST",{text:t,owner:"tony"});alert(JSON.stringify(r).slice(0,300))}
let REC=null,CHUNKS=[];
async function voice(){
 const vb=document.getElementById("vbtn");
 if(REC&&REC.state==="recording"){REC.stop();return}
 try{
  const st=await navigator.mediaDevices.getUserMedia({audio:true});
  CHUNKS=[];REC=new MediaRecorder(st);
  REC.ondataavailable=e=>{if(e.data.size)CHUNKS.push(e.data)};
  REC.onstop=async()=>{
   st.getTracks().forEach(t=>t.stop());vb.textContent="🎤 Voice";
   const blob=new Blob(CHUNKS,{type:"audio/webm"});
   vb.textContent="…transcribing";
   const buf=await blob.arrayBuffer();const u8=new Uint8Array(buf);let bin="";
   for(let i=0;i<u8.length;i+=8192)bin+=String.fromCharCode.apply(null,u8.subarray(i,i+8192));
   const cid=document.getElementById("cid").value.trim();
   const r=await j("/voice","POST",{audio_b64:btoa(bin),filename:"voice.webm",card_id:cid||null});
   vb.textContent="🎤 Voice";alert(JSON.stringify(r).slice(0,300));load();
  };
  REC.start();vb.textContent="■ stop";vb.style.background="#7f3a3a";
 }catch(e){alert("mic error: "+e)}
}
document.getElementById("vfile").addEventListener("change",async e=>{
 const f=e.target.files[0];e.target.value="";if(!f)return;
 const rd=new FileReader();rd.onload=async()=>{
  const b64=String(rd.result).split(",")[1];
  const cid=document.getElementById("cid").value.trim();
  alert("analyzing…");
  const r=await j("/vision","POST",{image_b64:b64,mime:f.type||"image/jpeg",card_id:cid||null});
  alert(JSON.stringify(r).slice(0,400));load();
 };rd.readAsDataURL(f);
});
function vizpanel(){const p=document.getElementById("vizp");p.style.display=p.style.display==="none"?"block":"none";if(p.style.display==="block")viznowfetch()}
function musicpanel(){const p=document.getElementById("mp");p.style.display=p.style.display==="none"?"block":"none";if(p.style.display==="block"&&!p.dataset.ld){document.getElementById("mpf").src="https://tony-dell.taila0626a.ts.net/apps/music/";p.dataset.ld="1"}}
function remotepanel(){const p=document.getElementById("rp");p.style.display=p.style.display==="none"?"block":"none";if(p.style.display==="block"&&!p.dataset.ld){document.getElementById("rpf").src="https://tony-dell.taila0626a.ts.net/apps/guac/";p.dataset.ld="1"}}
async function viznowfetch(){const r=await j("/viznow","GET");const n=document.getElementById("viznow");const v=r&&r.viz;if(!v){n.textContent="idle";return}const what=v.action?("cmd:"+v.action):(v.preset||String(v.navidrome||v.src||"").split("/").pop()||"?");n.textContent="now: "+what+(v.theme?" · "+v.theme:"")}
async function vizsend(){const src=document.getElementById("vsrc").value.trim();const preset=document.getElementById("vpreset").value;if(!src&&!preset)return alert("need src or preset");const b={viz:document.getElementById("voviz").checked};if(src)b.src=src;if(preset)b.preset=preset;const t=document.getElementById("vtheme").value;if(t)b.theme=t;const r=await j("/vizsend","POST",b);alert(JSON.stringify(r).slice(0,300));viznowfetch()}
async function vizaction(a){const r=await j("/vizsend","POST",{action:a,viz:document.getElementById("voviz").checked});alert(JSON.stringify(r).slice(0,300));viznowfetch()}
async function vizphone(){const src=document.getElementById("vsrc").value.trim();const r=await j("/vizplay","POST",{src:src||null});alert(JSON.stringify(r).slice(0,300))}
async function vizstop(){const r=await j("/vizplay","POST",{stop:true});alert(JSON.stringify(r).slice(0,200))}
load();setInterval(load,120000);
if(location.hash)show(decodeURIComponent(location.hash.slice(1)));
</script>"""


# ---------- MCP agent surface ----------
# JSON-RPC 2.0 over POST /mcp (edge path /apps/phoneapp/mcp — the
# prefix is stripped before it reaches us). Plain-JSON responses, no
# SSE: enough for request/response tools. Gives OpenChamber,
# Antigravity and any MCP client board + phone control without
# tailnet ssh or per-endpoint knowledge. Read tools hit board-api via
# api(); write tools use the same POST doors as /api/*.

MCP_LATEST = "2025-06-18"

MCP_TOOLS = [
    {"name": "phone_status",
     "description": "Chaba phone vitals from ~/status.json: app version, "
                    "voice ws_state, battery, network, persona, uptime.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "board_attention",
     "description": "Needs-you/attention feed — open decisions, waits "
                    "and failures across the kanban.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "board_cards",
     "description": "List kanban cards; optional column filter.",
     "inputSchema": {"type": "object", "properties": {
         "column": {"type": "string",
                    "description": "backlog|doing|review|done"},
         "id": {"type": "string", "description": "single card id"},
         "limit": {"type": "integer", "default": 50}},
      "required": []}},
    {"name": "board_comment",
     "description": "Add a comms comment to a card.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string"}, "text": {"type": "string"},
         "from": {"type": "string", "default": "agent"}},
      "required": ["id", "text"]}},
    {"name": "board_card",
     "description": "Create a kanban card (id auto if omitted).",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string"}, "title": {"type": "string"},
         "column": {"type": "string", "default": "backlog"},
         "priority": {"type": "string",
                      "enum": ["high", "medium", "low"]},
         "brief": {"type": "string"}, "spec": {"type": "string"},
         "tags": {"type": "string", "description": "comma list"}},
      "required": ["title"]}},
    {"name": "board_action",
     "description": "Move/queue/retry/retire a card.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string"},
         "do": {"type": "string",
                "enum": ["move", "queue", "retry", "retire"]},
         "column": {"type": "string"},
         "reason": {"type": "string"},
         "from": {"type": "string", "default": "agent"}},
      "required": ["id", "do"]}},
    {"name": "board_request",
     "description": "Attach a request (with optional clickable "
                    "options) to a card — for questions waiting on a "
                    "human.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string"}, "ask": {"type": "string"},
         "options": {"type": "array",
                     "items": {"type": "string"},
                     "description": "plain labels or 'id|label|action'"},
         "suggested": {"type": "string"},
         "from": {"type": "string", "default": "agent"}},
      "required": ["id", "ask"]}},
    {"name": "board_respond",
     "description": "Answer an open card request.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string"}, "request_id": {"type": "string"},
         "answer": {"type": "string"},
         "from": {"type": "string", "default": "agent"}},
      "required": ["id", "request_id", "answer"]}},
    {"name": "inbox_add",
     "description": "Add a focus-inbox entry (loose asks/ideas).",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string"},
         "owner": {"type": "string", "default": "tony"}},
      "required": ["text"]}},
    {"name": "phone_debug_status",
     "description": "Rich app debug status from the on-device DebugServer "
                    "(127.0.0.1:8001 via /app proxy): version, persona, "
                    "ws_state, plus recent DebugLog entries. Works even "
                    "when Termux ssh is dead — the app FGS owns it.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "phone_logs",
     "description": "Tail of the app's structured DebugLog ring "
                    "(WS events, persona claims, crashes breadcrumbs).",
     "inputSchema": {"type": "object", "properties": {
         "n": {"type": "integer", "default": 200,
               "description": "entries (max ~500)"}},
      "required": []}},
    {"name": "phone_screenshot",
     "description": "PNG screenshot of the app's foreground window "
                    "(PixelCopy — only when the Chaba app UI is in "
                    "front; 409 otherwise).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "phone_cmd",
     "description": "Run an allowlisted phone-cmd verb on the app "
                    "(status|location|photo|mic|wake|revive) via the "
                    "loopback debug server — instant, no card-comms "
                    "poll delay.",
     "inputSchema": {"type": "object", "properties": {
         "cmd": {"type": "string",
                 "description": "e.g. 'status', 'revive', 'mic 10'"}},
      "required": ["cmd"]}},
    {"name": "compose_status",
     "description": "KK music composer job status by task_id.",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "string"}}, "required": ["task_id"]}},
]


def _mcp_text(payload):
    """Wrap a JSON-able payload as an MCP tool text result."""
    return {"content": [{"type": "text",
                         "text": json.dumps(payload, ensure_ascii=False,
                                            default=str)}]}


def _mcp_tool_result(rid, payload):
    return {"jsonrpc": "2.0", "id": rid,
            "result": {"content": [{"type": "text", "text":
                                    json.dumps(payload, ensure_ascii=False,
                                               default=str)}]}}


def _mcp_call(name, args):
    """Dispatch one tools/call. Returns (ok, payload-dict-or-error)."""
    a = args or {}
    if name == "phone_status":
        try:
            doc = status_doc()
            if doc:
                return True, doc
            return False, {"error": "status.json unreadable"}
        except Exception as e:
            return False, {"error": f"status.json unreadable: {e}"}
    if name == "board_attention":
        code, d = api("GET", "/board/attention")
        return code == 200, d
    if name == "board_cards":
        qs = "?limit=%s" % int(a.get("limit") or 50)
        if a.get("column"):
            qs += "&column=" + str(a["column"])
        if a.get("id"):
            qs += "&id=" + str(a["id"])
        code, d = api("GET", "/cards" + qs)
        return code == 200, d
    if name == "board_comment":
        code, d = api("POST", "/comment",
                      {"id": a["id"], "from": a.get("from") or "agent",
                       "text": a["text"]})
        return code == 200, d
    if name == "board_card":
        body = {"title": a["title"], "column": a.get("column") or "backlog"}
        for k in ("id", "priority", "brief", "spec"):
            if a.get(k):
                body[k] = a[k]
        if a.get("tags"):
            body["tags"] = [t.strip() for t in str(a["tags"]).split(",")
                            if t.strip()]
        code, d = api("POST", "/card", body)
        return code == 200, d
    if name == "board_action":
        body = {"id": a["id"], "from": a.get("from") or "agent",
                "do": a["do"]}
        if a.get("column"):
            body["column"] = a["column"]
        if a["do"] == "retire":
            body["reason"] = a.get("reason") or "retired via mcp"
        code, d = api("POST", "/action", body)
        return code == 200, d
    if name == "board_request":
        opts = []
        for spec in (a.get("options") or []):
            parts = [p.strip() for p in str(spec).split("|")]
            if len(parts) == 1:
                opts.append(parts[0])
            elif len(parts) >= 2:
                o = {"id": parts[0], "label": parts[1]}
                if len(parts) > 2 and parts[2].lower() in (
                        "queue", "retry", "close", "hold", "none"):
                    o["action"] = parts[2].lower()
                opts.append(o)
        body = {"id": a["id"], "from": a.get("from") or "agent",
                "ask": a["ask"]}
        if opts:
            body["options"] = opts
        if a.get("suggested"):
            body["suggested"] = a["suggested"]
        code, d = api("POST", "/request", body)
        return code == 200, d
    if name == "board_respond":
        code, d = api("POST", "/respond",
                      {"id": a["id"], "request_id": a["request_id"],
                       "from": a.get("from") or "agent",
                       "answer": a["answer"]})
        return code == 200, d
    if name == "inbox_add":
        code, d = api("POST", "/inbox",
                      {"text": a["text"], "owner": a.get("owner") or "tony"})
        return code == 200, d
    if name == "phone_debug_status":
        code, ct, raw = app_proxy("GET", "/status")
        try:
            return code == 200, json.loads(raw or b"{}")
        except Exception:
            return False, {"error": raw[:300].decode(errors="replace")}
    if name == "phone_logs":
        n = int((args or {}).get("n") or 200)
        code, ct, raw = app_proxy("GET", "/logs", f"n={n}")
        return code == 200, {"logs": raw.decode(errors="replace")}
    if name == "phone_screenshot":
        code, ct, raw = app_proxy("GET", "/screenshot")
        if code == 200 and ct.startswith("image/"):
            import base64
            return True, {"_image": base64.b64encode(raw).decode(),
                          "_mime": ct}
        return False, {"error": raw[:300].decode(errors="replace"),
                       "http": code}
    if name == "phone_cmd":
        cmd = str((args or {}).get("cmd") or "").strip()
        if not cmd:
            return False, {"error": "cmd required"}
        code, ct, raw = app_proxy("POST", "/cmd",
                                  body=json.dumps({"cmd": cmd}))
        try:
            return code == 200, json.loads(raw or b"{}")
        except Exception:
            return False, {"error": raw[:300].decode(errors="replace")}
    if name == "compose_status":
        code, d = compose_status(str(a.get("task_id") or ""))
        return code == 200, d
    return False, {"error": f"unknown tool {name}"}


def mcp_handle(payload):
    """One JSON-RPC message or batch -> response dict|list|None.
    Notifications (no id) get no reply per JSON-RPC."""
    def one(msg):
        rid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": MCP_LATEST,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "chaba-phone", "version": "1.0"}}}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": rid, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": rid,
                    "result": {"tools": MCP_TOOLS}}
        if method == "tools/call":
            name = (params.get("name") or "")
            ok, payload = _mcp_call(name, params.get("arguments"))
            if ok:
                return {"jsonrpc": "2.0", "id": rid,
                        "result": _mcp_tool_result(rid, payload)["result"]}
            return {"jsonrpc": "2.0", "id": rid,
                    "result": {"content": [{"type": "text",
                            "text": json.dumps(payload, default=str)}],
                               "isError": True}}
        if rid is None:
            return None
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32601,
                          "message": f"method not found: {method}"}}
    if isinstance(payload, list):
        out = [r for r in (one(m) for m in payload) if r is not None]
        return out or None
    return one(payload) if isinstance(payload, dict) else None

class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = urlparse(self.path).path
        if p.startswith("/apps/board-api/"): p = "/api/" + p[len("/apps/board-api/"):]
        elif p.startswith("/apps/board/"): p = "/" + p[len("/apps/board/"):]
        if p in ("/", "/index.html"):
            self._send(200, "<!doctype html><meta name=viewport content='width=device-width'><meta http-equiv=refresh content='0;url=/kanban'><a href=/kanban>kanban</a> · <a href=/files/>files</a> · <a href=/status.json>status</a>", "text/html")
        elif p == "/kanban":
            self._send(200, KANBAN_HTML, "text/html; charset=utf-8")
        elif p == "/compose":
            self._send(200, COMPOSE_HTML, "text/html; charset=utf-8")
        elif p == "/needs-you":
            self._send(200, NEEDS_YOU_HTML, "text/html; charset=utf-8")
        elif p.startswith("/api/"):
            u = urlparse(self.path)
            sub = u.path[5:] + (("?" + u.query) if u.query else "")
            base = sub.split("?")[0]
            if base == "attention":
                code, d = api("GET", "/board/attention")
            elif base == "viznow":
                code, d = viznow()
            elif base == "compose_status":
                code, d = compose_status((parse_qs(urlparse(self.path).query).get("task_id") or [""])[0])
            elif base == "compose_list":
                code, d = compose_list()
            elif base == "compose_screens":
                code, d = compose_screens()
            elif base == "cast_status":
                code, d = cast_status()
            elif base == "compose_voiceovers":
                os.makedirs(COMPOSE_VO, exist_ok=True)
                vos = [{"name": n, "bytes": os.path.getsize(os.path.join(COMPOSE_VO, n))}
                       for n in sorted(os.listdir(COMPOSE_VO), reverse=True)
                       if _vo_name_ok(n) and os.path.isfile(os.path.join(COMPOSE_VO, n))][:30]
                code, d = 200, {"voiceovers": vos}
            elif base == "compose_audio":
                nm = (parse_qs(urlparse(self.path).query).get("name") or [""])[0]
                if not _audio_name_ok(nm):
                    code, d = 400, {"error": "bad name"}
                else:
                    fp = os.path.join(COMPOSE_DIR, nm)
                    if not os.path.exists(fp):
                        code, d = 404, {"error": "not found"}
                    else:
                        ctype = "audio/wav" if nm.endswith(".wav") else ("audio/mpeg" if nm.endswith(".mp3") else "application/octet-stream")
                        size = os.path.getsize(fp)
                        self.send_response(200)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(size))
                        self.send_header("Accept-Ranges", "bytes")
                        self.end_headers()
                        with open(fp, "rb") as fh:
                            shutil.copyfileobj(fh, self.wfile, 1024 * 256)
                        return
            elif base.startswith("cards") or base.startswith("card/") or base == "queue" or base.startswith("board/"):
                code, d = api("GET", "/" + sub)
            else:
                code, d = 404, {"error": "unknown api " + sub}
            self._send(code or 502, json.dumps(d))
        elif p == "/manifest.json":
            self._send(200, MANIFEST, "application/manifest+json")
        elif p == "/icon-192.png":
            self._send(200, base64.b64decode(ICON_192), "image/png")
        elif p == "/icon-512.png":
            self._send(200, base64.b64decode(ICON_512), "image/png")
        elif p == "/mcp":
            self._send(405, json.dumps(
                {"jsonrpc": "2.0", "error": {"code": -32000,
                 "message": "MCP endpoint is POST-only (JSON-RPC)"}}),
                "application/json")
        elif p.startswith("/app/"):
            u = urlparse(self.path)
            sub = p[len("/app/"):]
            code, ct, raw = app_proxy("GET", "/" + sub, u.query or "")
            self._send(code or 502, raw, ct)
        elif p == "/status.json":
            try:
                self._send(200, json.dumps(status_doc()))
            except Exception:
                try:
                    self._send(200, open(os.path.join(HOME, "status.json"),
                                         "rb").read())
                except Exception:
                    self._send(404, "{}")
        elif p == "/files/" or p.startswith("/files/"):
            self._send(200, "file listing not enabled", "text/plain")
        else:
            self._send(404, "not found", "text/plain")
    def do_POST(self):
        p = urlparse(self.path).path
        if p.startswith("/apps/board-api/"): p = "/api/" + p[len("/apps/board-api/"):]
        elif p.startswith("/apps/board/"): p = "/" + p[len("/apps/board/"):]
        if p == "/mcp":
            ln = int(self.headers.get("Content-Length", 0))
            try: payload = json.loads(self.rfile.read(ln) or b"{}")
            except Exception: payload = {}
            resp = mcp_handle(payload)
            if resp is None:
                self._send(202, "", "text/plain")
            else:
                self._send(200, json.dumps(resp))
        elif p.startswith("/app/"):
            ln = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(ln) if ln else b""
            u = urlparse(self.path)
            sub = p[len("/app/"):]
            code, ct, raw = app_proxy("POST", "/" + sub,
                                      u.query or "", raw_body)
            self._send(code or 502, raw, ct)
        elif p.startswith("/api/"):
            ln = int(self.headers.get("Content-Length", 0))
            try: body = json.loads(self.rfile.read(ln) or b"{}")
            except Exception: body = {}
            sub = p[5:]
            if sub == "comment": code, d = api("POST", "/comment", body)
            elif sub == "inbox": code, d = api("POST", "/inbox", body)
            elif sub == "action": code, d = api("POST", "/action", body)
            elif sub == "request": code, d = api("POST", "/request", body)
            elif sub == "respond": code, d = api("POST", "/respond", body)
            elif sub == "attach": code, d = api("POST", "/attach", body)
            elif sub == "voice": code, d = voice(body)
            elif sub == "vision": code, d = vision(body)
            elif sub == "newcard": code, d = api("POST", "/card", body)
            elif sub == "vizsend": code, d = vizsend(body)
            elif sub == "vizplay": code, d = vizplay(body)
            elif sub == "compose": code, d = compose_release(body)
            elif sub == "compose_play": code, d = compose_play(body)
            elif sub == "compose_cast": code, d = compose_cast(body)
            elif sub == "cast_start": code, d = cast_set(True)
            elif sub == "cast_stop": code, d = cast_set(False)
            elif sub == "compose_voice_brief": code, d = compose_voice_brief(body)
            elif sub == "compose_style_note": code, d = compose_style_note(body)
            elif sub == "compose_project": code, d = compose_project(body)
            elif sub == "compose_mark": code, d = compose_mark(body)
            elif sub == "compose_mix": code, d = compose_mix(body)
            elif sub == "compose_voiceover": code, d = compose_voiceover(body)
            else: code, d = 404, {"error": "unknown api " + sub}
            self._send(code or 502, json.dumps(d))
        else:
            self._send(404, "not found", "text/plain")
    def log_message(self, *a): pass

# Dual-bind (SEC-3569): never 0.0.0.0 — the write API has no auth, so a
# wildcard bind exposed kanban writes to any LAN/wifi client. Serve
# 127.0.0.1 (PWA/WebAPK on-device) + the tailnet IP (fleet access) only.
# If tailscale0 is down the tailnet bind fails and we degrade to
# localhost-only — loudly logged, never silently reopen LAN.
import threading
from http.server import ThreadingHTTPServer

TAILNET_IP = "100.92.65.6"

def _serve(bind_ip):
    try:
        ThreadingHTTPServer((bind_ip, PORT), H).serve_forever()
    except OSError as e:
        print(f"[phoneapp] bind {bind_ip}:{PORT} failed: {e}", flush=True)

_threads = [threading.Thread(target=_serve, args=(_ip,), daemon=True)
            for _ip in ("127.0.0.1", TAILNET_IP)]
for _t in _threads:
    _t.start()
for _t in _threads:
    _t.join()  # returns only when every bind failed -> svc.sh respawns
