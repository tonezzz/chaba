#!/usr/bin/env python3
"""ada-ws-spike — Phase-0 Termux WS voice spike for chaba-phone.

Speaks the ada-ha-tony /ws protocol (pwa/app.js + backend/main.py):
  client -> server: binary Int16 PCM mono @16kHz + optional JSON control
  server -> client: binary Int16 PCM mono @24kHz + JSON event frames

Usage:
  python3 ada-ws-spike.py --flite "Hello Ada, what time is it?" [--out resp.wav]
  python3 ada-ws-spike.py --file turn.wav [--out resp.wav]
  python3 ada-ws-spike.py --live --seconds 8 [--out resp.wav]

Key: ~/ada-spike.key (raw ada-... key, mode 600). device_id is fixed so the
first run TOFU-binds the spike key to this device.
"""
import argparse, json, os, posixpath, queue, re, subprocess, sys, threading, time, wave
import urllib.parse, urllib.request

import websocket

WS_BASE = "wss://idc03.taila0626a.ts.net/apps/ha/ada-tony/ws"
HTTP_BASE = WS_BASE.replace("wss://", "https://").rsplit("/ws", 1)[0]
LANE_PATH = posixpath.dirname(urllib.parse.urlparse(WS_BASE).path)
SESSION_COOKIE = "ada_session"
DEVICE_ID = "termux-spike"
IN_RATE, OUT_RATE = 16000, 24000
CHUNK_MS = 100
CHUNK_BYTES = IN_RATE * 2 * CHUNK_MS // 1000  # 3200 bytes = 100ms s16le
KEY_PATH = os.path.expanduser("~/ada-spike.key")
TMP = os.path.expanduser("~/spike-tmp")


def load_key():
    k = open(KEY_PATH).read().strip()
    if not k.startswith("ada-"):
        sys.exit(f"bad key file {KEY_PATH}")
    return k


def session_cookie(key):
    """Trade the spike key for an ada_session cookie so the ws handshake
    carries no api_key — the key in the query string lands in the
    backend's uvicorn access log (SEC-2888). Returns the cookie value or
    None; callers fall back to api_key."""
    try:
        req = urllib.request.Request(
            HTTP_BASE + "/api/auth/session",
            data=json.dumps({"api_key": key, "device_id": DEVICE_ID,
                             "path": LANE_PATH}).encode(),
            headers={"Content-Type": "application/json"})
        r = urllib.request.urlopen(req, timeout=20)
        for h in r.headers.get_all("Set-Cookie") or []:
            m = re.match(r"\s*ada_session=([^;]+)", h)
            if m:
                return m.group(1)
    except Exception as e:
        print(f"[auth] session mint failed ({e}) — api_key fallback",
              file=sys.stderr)
    return None


def connect():
    key = load_key()
    tok = session_cookie(key)
    if tok:
        url = f"{WS_BASE}?device_id={DEVICE_ID}"
        ws = websocket.create_connection(url, timeout=30,
                                         suppress_origin=True,
                                         cookie=f"{SESSION_COOKIE}={tok}")
    else:
        url = f"{WS_BASE}?device_id={DEVICE_ID}&api_key={key}"
        ws = websocket.create_connection(url, timeout=30,
                                         suppress_origin=True)
    ws.settimeout(1.0)
    return ws


def to_16k_wav(src, dst):
    """Normalize any audio file to PCM16 mono 16kHz wav via ffmpeg."""
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", src, "-ac", "1", "-ar", str(IN_RATE),
                    "-f", "wav", "-acodec", "pcm_s16le", dst], check=True)
    return dst


def flite_wav(text, dst):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i",
                    f"flite=text='{text}':voice=slt",
                    "-ac", "1", "-ar", str(IN_RATE),
                    "-f", "wav", "-acodec", "pcm_s16le", dst], check=True)
    return dst


def wav_pcm(path):
    with wave.open(path, "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1, "want s16le mono"
        assert w.getframerate() == IN_RATE, f"want {IN_RATE}Hz wav"
        return w.readframes(w.getnframes())


def live_chunk_pcm(seconds):
    """Record `seconds` of mic via termux-microphone-record (opus) and
    decode to s16le 16kHz mono PCM. Returns bytes (may be short/empty)."""
    os.makedirs(TMP, exist_ok=True)
    opus = os.path.join(TMP, "mic.ogg")
    try:
        os.remove(opus)
    except OSError:
        pass
    subprocess.run(["termux-microphone-record", "-e", "opus",
                    "-l", str(int(seconds)), "-f", opus],
                   timeout=int(seconds) + 15, check=False)
    # the termux-api side finalizes asynchronously — wait until it reports
    # not recording (or file size stable) before decoding
    for _ in range(40):
        info = subprocess.run(["termux-microphone-record", "-i"],
                              capture_output=True, text=True, timeout=10)
        if '"isRecording": false' in (info.stdout or ""):
            break
        time.sleep(0.25)
    time.sleep(0.3)
    if not os.path.exists(opus) or os.path.getsize(opus) < 200:
        return b""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error",
                        "-i", opus, "-f", "s16le", "-ac", "1",
                        "-ar", str(IN_RATE), "pipe:1"],
                       capture_output=True, timeout=30)
    return p.stdout or b""


class Collector(threading.Thread):
    """Reads ws frames, records event timeline + response PCM."""

    def __init__(self, ws):
        super().__init__(daemon=True)
        self.ws = ws
        self.events = []          # (t_ms, kind, detail)
        self.audio_bytes = 0
        self.first_audio_t = None
        self.transcript_user = ""
        self.transcript_assistant = ""
        self.done = threading.Event()
        self.resp_pcm = bytearray()
        self.t0 = None

    def mark(self):
        return None if self.t0 is None else (time.monotonic() - self.t0) * 1000

    def run(self):
        while not self.done.is_set():
            try:
                frame = self.ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            except Exception as e:
                self.events.append((self.mark(), "ws_error", str(e)[:120]))
                break
            t = self.mark()
            if isinstance(frame, bytes):
                self.audio_bytes += len(frame)
                if self.first_audio_t is None:
                    self.first_audio_t = t
                self.resp_pcm.extend(frame)
                continue
            try:
                msg = json.loads(frame)
            except ValueError:
                self.events.append((t, "text", frame[:120]))
                continue
            typ = msg.get("type", "?")
            detail = {k: v for k, v in msg.items() if k != "type"}
            self.events.append((t, typ, detail))
            if typ == "user_transcript":
                self.transcript_user += str(detail.get("text", ""))
            elif typ == "assistant_transcript_delta":
                self.transcript_assistant += str(detail.get("text", ""))
            elif typ == "response_completed":
                # give a small tail for trailing audio, then stop
                threading.Timer(1.5, self.done.set).start()


def save_wav24(path, pcm):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(OUT_RATE)
        w.writeframes(bytes(pcm))


def stream_pcm(ws, pcm, realtime=True):
    """Send PCM in CHUNK_MS slices; returns send duration seconds."""
    t_start = time.monotonic()
    off = 0
    while off < len(pcm):
        ws.send_binary(pcm[off:off + CHUNK_BYTES])
        off += CHUNK_BYTES
        if realtime:
            time.sleep(CHUNK_MS / 1000.0)
    return time.monotonic() - t_start


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flite", metavar="TEXT")
    ap.add_argument("--file", metavar="WAV")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--seconds", type=float, default=8.0,
                    help="live-mode record window")
    ap.add_argument("--collect", type=float, default=30.0,
                    help="seconds to collect events after send ends")
    ap.add_argument("--out", metavar="WAV24")
    ap.add_argument("--no-realtime", action="store_true")
    args = ap.parse_args()

    if not (args.flite or args.file or args.live):
        ap.error("need --flite, --file, or --live")

    os.makedirs(TMP, exist_ok=True)
    if args.flite:
        src = flite_wav(args.flite, os.path.join(TMP, "turn.wav"))
        pcm = wav_pcm(src)
        label = f"flite:{args.flite[:40]}"
    elif args.file:
        src = to_16k_wav(args.file, os.path.join(TMP, "turn.wav"))
        pcm = wav_pcm(src)
        label = f"file:{args.file}"
    else:
        pcm = None
        label = f"live:{args.seconds}s"

    ws = connect()
    col = Collector(ws)
    col.t0 = time.monotonic()
    col.start()

    # wait for ready (or first event)
    t_conn = time.monotonic()
    ready_t = None
    while time.monotonic() - t_conn < 30:
        for t, kind, detail in col.events:
            if kind == "ready":
                ready_t = t
                break
        if ready_t is not None:
            break
        time.sleep(0.05)
    print(f"[conn] ws open +{(time.monotonic()-t_conn)*1000:.0f}ms "
          f"ready={'yes' if ready_t is not None else 'TIMEOUT'}")

    send_secs = 0.0
    silence = b"\x00" * CHUNK_BYTES
    if args.live:
        # chunked mic: record+decode+stream per chunk until window elapsed
        t_end = time.monotonic() + args.seconds
        chunk_s = 2.0
        while time.monotonic() < t_end:
            c = live_chunk_pcm(chunk_s)
            if c:
                send_secs += stream_pcm(ws, c, realtime=not args.no_realtime)
            # small gap is inherent (record process restart)
    else:
        pad = b"\x00" * (IN_RATE * 2 // 2)  # 0.5s leading silence
        send_secs = stream_pcm(ws, pad + pcm, realtime=not args.no_realtime)
    t_sent = col.mark()
    audio_secs = (len(pcm) / 2 / IN_RATE) if pcm else None
    print(f"[send] {label} audio={audio_secs if audio_secs is not None else 'live'}s "
          f"stream={send_secs:.1f}s ended@{t_sent:.0f}ms")

    # collect phase — keep streaming silence like an open mic so server-side
    # VAD sees end-of-speech and turn boundaries (PWA never stops sending)
    deadline = time.monotonic() + args.collect
    while time.monotonic() < deadline and not col.done.is_set():
        try:
            ws.send_binary(silence)
        except Exception:
            break
        time.sleep(CHUNK_MS / 1000.0)
    col.done.set()
    try:
        ws.close()
    except Exception:
        pass

    # report
    ev = col.events
    first_audio = col.first_audio_t
    user_t = next((t for t, k, _ in ev if k == "user_transcript"), None)
    resp_t = next((t for t, k, _ in ev if k == "response_started"), None)
    comp_t = next((t for t, k, _ in ev if k == "response_completed"), None)
    base = t_sent or 0
    print("\n=== TIMELINE (ms relative to send-end; negative=before) ===")
    for t, k, d in ev:
        rel = None if t is None else t - base
        print(f"  {rel if rel is not None else -1:>9} {k} {str(d)[:100]}")
    print("\n=== METRICS ===")
    print(f"  user_transcript @ {(user_t-base) if user_t is not None else 'n/a'} ms")
    print(f"  response_started @ {(resp_t-base) if resp_t is not None else 'n/a'} ms")
    print(f"  first_audio_byte  @ {(first_audio-base) if first_audio is not None else 'n/a'} ms")
    print(f"  response_completed @ {(comp_t-base) if comp_t is not None else 'n/a'} ms")
    print(f"  audio_bytes={col.audio_bytes} (~{col.audio_bytes/2/OUT_RATE:.1f}s @24k)")
    print(f"  user_text={col.transcript_user!r}")
    print(f"  assistant_text={col.transcript_assistant[:300]!r}")
    if args.out and col.resp_pcm:
        save_wav24(args.out, col.resp_pcm)
        print(f"  saved {args.out}")


if __name__ == "__main__":
    main()
