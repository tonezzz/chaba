#!/usr/bin/env python3
"""mddb-bridge — stdio-to-Streamable-HTTP bridge for MDDB MCP.

Devin's MCP client does not support the Streamable HTTP transport that mddbd
uses. This bridge reads JSON-RPC messages on stdin, POSTs them to the MDDB
MCP HTTP endpoint, and writes the JSON-RPC responses back to stdout.
"""
import json
import os
import sys
import urllib.error
import urllib.request

MCP_URL = os.environ.get("MDDB_MCP_URL", "http://localhost:9000/mcp")

_session_id = None


def _post(msg: str) -> str | None:
    global _session_id
    data = msg.encode("utf-8")
    req = urllib.request.Request(
        MCP_URL,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    if _session_id:
        req.add_header("Mcp-Session-Id", _session_id)

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            new_sid = resp.getheader("Mcp-Session-Id")
            if new_sid:
                _session_id = new_sid
            body = resp.read()
            if body:
                return body.decode("utf-8")
            return None
    except urllib.error.HTTPError as exc:
        return json.dumps(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32603,
                    "message": f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}",
                },
            }
        )
    except Exception as exc:
        return json.dumps(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32603, "message": str(exc)},
            }
        )


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        resp = _post(line)
        if resp is not None:
            print(resp, flush=True)


if __name__ == "__main__":
    main()
