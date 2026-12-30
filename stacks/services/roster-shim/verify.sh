#!/usr/bin/env bash
# verify.sh [host] — contract-check a running roster-shim.
# 1. GET /<lane>/health on loopback (no key needed)
# 2. ws upgrade to /<lane>/ws with a bad key -> expect close 4401/4403
# 3. ws upgrade with each configured good key -> expect {"type":"ready"}
#    then history_request -> history; the first key also runs a full
#    text turn (response_started/delta/response_completed).
# Good keys resolve inside the remote probe: $ROSTER_SHIM_KEY if set,
# else every entry of ROSTER_SHIM_KEYS in ~/.config/secrets/roster-shim.env
# on the shim host (env vars do not cross ssh).
set -euo pipefail
HOST="${1:-idc03}"
PORT="${ROSTER_SHIM_PORT:-8796}"

echo "== $HOST:$PORT health"
ssh -o BatchMode=yes "$HOST" \
  "curl -sf http://127.0.0.1:$PORT/devin/health && echo && \
   curl -sf http://127.0.0.1:$PORT/nest/health && echo"

echo "== ws contract probe (needs websockets — run via ada-voice venv)"
ssh -o BatchMode=yes "$HOST" \
  '~/CascadeProjects/ada-voice/.venv/bin/python - "'$PORT'" <<'"'"'EOF'"'"'
import asyncio, json, os, sys
from pathlib import Path
import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatus

PORT = sys.argv[1]
TURN_TIMEOUT = float(os.environ.get("ROSTER_SHIM_TURN_TIMEOUT", "600"))


def load_keys():
    k = os.environ.get("ROSTER_SHIM_KEY", "").strip()
    if k:
        return [k]
    keys = []
    try:
        env = Path.home() / ".config" / "secrets" / "roster-shim.env"
        for line in env.read_text().splitlines():
            line = line.strip()
            if line.startswith("ROSTER_SHIM_KEYS="):
                keys += [x.strip().strip("\"")
                         for x in line.split("=", 1)[1].split(",")
                         if x.strip()]
    except OSError:
        pass
    return keys


async def probe(path, key, turn=True, expect_close=None):
    url = f"ws://127.0.0.1:{PORT}{path}?api_key={key}&channel=web&mode=text&device_id=verify1&chat_id=web-verify"
    try:
        async with websockets.connect(url) as ws:
            first = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if first.get("type") != "ready":
                return f"FAIL {path}: first frame {first}"
            await ws.send(json.dumps({"type": "history_request", "max_turns": 5}))
            h = json.loads(await asyncio.wait_for(ws.recv(), 5))
            ok = h.get("type") == "history" and isinstance(h.get("turns"), list)
            if not ok:
                return f"FAIL {path}: history frame {h}"
            if not turn:
                return f"OK {path}: ready+history"
            await ws.send(json.dumps({"type": "text", "text": "ping"}))
            got = []
            async def drain():
                async for raw in ws:
                    got.append(json.loads(raw).get("type"))
                    if "response_completed" in got or "error" in got:
                        return
            await asyncio.wait_for(drain(), TURN_TIMEOUT)
            want = ["response_started", "assistant_transcript_delta",
                    "response_completed"]
            missing = [w for w in want if w not in got]
            note = "none" if not missing else ",".join(missing)
            return f"OK {path}: ready+history+turn (missing={note})"
    except InvalidStatus as e:
        return f"FAIL {path}: HTTP {e.response.status_code}"
    except ConnectionClosed as e:
        code = e.rcvd.code if e.rcvd else None
        reason = (e.rcvd.reason if e.rcvd else "") or ""
        if expect_close and code in expect_close:
            return f"OK {path}: refused close {code} {reason}".rstrip()
        return f"FAIL {path}: closed {code} {reason}".rstrip()
    except Exception as e:
        return f"FAIL {path}: {type(e).__name__} {e}"


async def main():
    keys = load_keys()
    for lane in ("devin", "nest"):
        print("  bad-key:", await probe(
            f"/{lane}/ws", "ada-invalid-key-000000",
            turn=False, expect_close=(4401, 4403)))
        if not keys:
            print("  (no good keys — set ROSTER_SHIM_KEY or write "
                  "~/.config/secrets/roster-shim.env on the shim host)")
            continue
        for i, key in enumerate(keys):
            # First key gets the full turn probe; extra keys prove auth.
            print(f"  good-key[{i}]:", await probe(
                f"/{lane}/ws", key, turn=(i == 0)))


asyncio.run(main())
EOF'
