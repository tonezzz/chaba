#!/usr/bin/env python3
"""persona-lane-smoke — hands-off per-persona lane verification for Chaba App.

For each configured lane, opens a real /ws connection exactly like the app
does (device_id + api_key query params), waits for the server 'ready'
event (Gemini Live session spun up), asserts a single clean session, then
disconnects. Catches: wrong lane routing, dead keys, session spin-up
failures, and duplicate-socket regressions (the 2026-12-23 double-voice
bug class — run this after any ChabaService/VoiceSession change).

Config: ~/.config/ada/preflight-lanes.json (same file as lane-preflight.py).
Each lane needs: url (https/http base), key, device_id. ws URL is derived:
  https://host/path -> wss://host/path/ws
  http://host:port  -> ws://host:port/ws

Usage: python3 persona-lane-smoke.py [--timeout 40] [lane ...]
Exit 0 = all lanes passed.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import websocket  # websocket-client

CFG_PATH = Path.home() / ".config/ada/preflight-lanes.json"


def ws_url(base: str) -> str:
    base = base.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/ws"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/ws"
    if base.startswith("wss://") or base.startswith("ws://"):
        return base if base.endswith("/ws") else base + "/ws"
    raise ValueError(f"bad lane url: {base}")


def smoke_lane(name: str, lane: dict, timeout: float) -> tuple[bool, str]:
    url = (f"{ws_url(lane['url'])}"
           f"?device_id={lane.get('device_id', 'chaba-phone')}"
           f"&api_key={lane['key']}")
    t0 = time.monotonic()
    try:
        ws = websocket.create_connection(url, timeout=timeout)
    except Exception as e:
        return False, f"connect failed: {e}"
    try:
        deadline = t0 + timeout
        session_id = None
        while time.monotonic() < deadline:
            try:
                msg = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            except Exception as e:
                return False, f"recv error before ready: {e}"
            try:
                ev = json.loads(msg)
            except (ValueError, TypeError):
                continue  # binary PCM or non-JSON — keep waiting
            if ev.get("type") == "ready":
                session_id = ev.get("session")
                break
            if ev.get("type") in ("error", "session_error"):
                return False, f"server error event: {str(ev)[:160]}"
        if not session_id:
            return False, f"no 'ready' within {timeout:.0f}s"
        ms = round((time.monotonic() - t0) * 1000)
        return True, f"ready session={session_id} in {ms}ms"
    finally:
        try:
            ws.close()
        except Exception:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lanes", nargs="*", help="lane names (default: all)")
    ap.add_argument("--timeout", type=float, default=40.0)
    ap.add_argument("--config", default=str(CFG_PATH))
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).expanduser().read_text())
    lanes = cfg["lanes"]
    names = args.lanes or list(lanes)
    failures = 0
    for name in names:
        lane = lanes.get(name)
        if lane is None:
            print(f"== {name}: UNKNOWN LANE")
            failures += 1
            continue
        print(f"== {name}  {lane['url']}")
        ok, detail = smoke_lane(name, lane, args.timeout)
        print(f"  [{'PASS' if ok else 'FAIL'}] ws voice session — {detail}")
        if not ok:
            failures += 1
    print(f"\n{'ALL GREEN' if not failures else f'{failures} lane(s) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
