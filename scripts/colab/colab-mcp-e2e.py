#!/usr/bin/env python3
"""colab-mcp-e2e.py — end-to-end probe for the official colab-mcp bridge.

Card colab-lane-hardening item 5: ssot.mcp.yml declares colab-mcp on
tony_omen (run-colab-mcp.sh -> uvx googlecolab/colab-mcp) with
BROWSER=chrome-cdp-open.sh, but open_colab_browser_connection had never
been exercised end-to-end. This script IS that exercise:

  1. spawn the colab-mcp server over stdio (MCP initialize + tools/list)
  2. call open_colab_browser_connection
  3. verify a NEW tab appears on the CDP automation Chrome — proof the
     BROWSER= helper routed the URL into the playlive profile instead of
     spawning a separate un-driveable window

Run on the host where colab-mcp is configured (tony_omen):

    python3 scripts/colab/colab-mcp-e2e.py [--server run-colab-mcp.sh]
        [--cdp http://127.0.0.1:9228] [--timeout 90]

Env overrides: COLAB_MCP_SERVER (command), CDP_URL, E2E_TIMEOUT_S.
Exit 0 = bridge verified; 1 = a stage failed; 2 = server/tool missing.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def mcp_session(cmd):
    """Spawn the MCP server, run initialize/tools-list, return
    (proc, send_fn, pending_id_counter). Lines are JSON-RPC on stdio."""
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, bufsize=1)
    state = {"id": 0, "responses": {}}

    def send(method, params=None, is_notification=False):
        state["id"] += 1
        rid = state["id"]
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not is_notification:
            msg["id"] = rid
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        return rid

    def read_until(rid, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                return None
            try:
                m = json.loads(line)
            except json.JSONDecodeError:
                continue
            if m.get("id") == rid:
                return m
        return None

    return proc, send, read_until


def cdp_targets(cdp_url):
    try:
        with urllib.request.urlopen(f"{cdp_url}/json", timeout=5) as r:
            return json.loads(r.read())
    except Exception:
        return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--server",
                    default=os.environ.get(
                        "COLAB_MCP_SERVER",
                        os.path.expanduser(
                            "~/.local/bin/run-colab-mcp.sh")),
                    help="colab-mcp server command (default: deployed wrapper)")
    ap.add_argument("--cdp", default=os.environ.get(
        "CDP_URL", "http://127.0.0.1:9228"))
    ap.add_argument("--timeout", type=int, default=int(
        os.environ.get("E2E_TIMEOUT_S", "90")))
    args = ap.parse_args()

    server = args.server.split()
    if not os.path.exists(server[0]) and "/" not in server[0]:
        server = ["sh", "-c", args.server]

    log(f"stage 1: spawn {' '.join(server)}")
    try:
        proc, send, read_until = mcp_session(server)
    except FileNotFoundError as e:
        log(f"FAIL: server command not found: {e}")
        return 1

    try:
        rid = send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "colab-mcp-e2e", "version": "1"}})
        r = read_until(rid, 30)
        if not r or "result" not in r:
            log(f"FAIL: initialize -> {r}")
            return 2
        log(f"initialize ok: {r['result'].get('serverInfo', {})}")
        send("notifications/initialized", is_notification=True)

        rid = send("tools/list")
        r = read_until(rid, 30)
        tools = ((r or {}).get("result", {}).get("tools") or [])
        names = [t.get("name") for t in tools]
        log(f"tools/list: {len(names)} tools")
        target = next((n for n in names
                       if "browser_connection" in n
                       or "open_colab" in n), None)
        if not target:
            log(f"FAIL: no open_colab_browser_connection-like tool; "
                f"saw: {names[:20]}")
            return 2
        schema = next(t for t in tools if t.get("name") == target)
        log(f"target tool: {target} schema={json.dumps(schema.get('inputSchema', {}))[:300]}")

        before = {t.get("id") or t.get("url") for t in cdp_targets(args.cdp)}
        log(f"stage 2: call {target} (CDP baseline {len(before)} targets)")
        rid = send("tools/call",
                   {"name": target, "arguments": {}})
        r = read_until(rid, args.timeout)
        call_result = (r or {}).get("result")
        log(f"tools/call -> {json.dumps(call_result)[:400] if call_result else r}")

        log("stage 3: watch CDP for the routed tab")
        deadline = time.time() + args.timeout
        new_tabs = []
        while time.time() < deadline:
            for t in cdp_targets(args.cdp):
                key = t.get("id") or t.get("url")
                if key not in before and (
                        "colab" in (t.get("url") or "")
                        or "accounts.google" in (t.get("url") or "")):
                    new_tabs.append(t)
            if new_tabs:
                break
            time.sleep(3)
        if not new_tabs:
            log("FAIL: no new colab/accounts tab on CDP Chrome — "
                "BROWSER=chrome-cdp-open.sh may not be routing into the "
                "automation profile (check the service is up and the "
                "profile dir matches)")
            return 1
        for t in new_tabs:
            log(f"PASS: new tab via CDP: {t.get('title','?')[:60]} "
                f"{t.get('url','')[:90]}")
        return 0
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
