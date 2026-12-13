#!/usr/bin/env python3
"""agy-readonly — read-only MCP stdio server for the Antigravity `agy` CLI lane.

Card nesttools-antigravity-decide (OPS-1927): cheapest possible test of the
federation claim "any MCP client inherits the catalog" before OPS-1891
generators exist. agy auth is a consumer Google account with no fleet
identity (SEC-1926 pending), so this server exposes ONLY read tools —
no write doors, by construction.

Three surfaces, selected with --surface (one agy `mcp add` entry each):

  ssot   - grep/read over $CHABA_REPO/docs/ssot (default ~/CascadeProjects/chaba)
  board  - GET-only against the board-api read door (card/queue/cards/host-status)
  mddb   - MDDB /v1/search + /v1/vector-search (keyword + semantic recall)

Protocol: newline-delimited JSON-RPC over stdio (same shape as
scripts/mcp_debug/server.py — no external deps, Python 3.9+).

Env overrides: CHABA_REPO, BOARD_API, MDDB_URL.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime

CHABA_REPO = os.environ.get("CHABA_REPO", os.path.expanduser("~/CascadeProjects/chaba"))
SSOT_ROOT = os.path.join(CHABA_REPO, "docs", "ssot")
BOARD_API = os.environ.get("BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MDDB_URL = os.environ.get("MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")

# --- NestTools telemetry (card nesttools-telemetry-agy-opencode-
# instrumentation) -------------------------------------------------------
# agy has no post-hoc tool-call log, so this server IS the call-recording
# surface for the MCP tools it owns (board/ssot/mddb). Every tools/call
# appends one canonical tool_call event — names + status only, never
# args/results — to the standard sink. Best-effort: telemetry failure
# must never break the MCP response path.
TOOL_CALLS_LOG = os.environ.get(
    "CHABA_TOOL_CALLS_LOG",
    os.path.expanduser("~/var/chaba/reports/tool-calls.jsonl"))
_TELEMETRY_HOST = os.uname().nodename.split(".")[0]
# agy spawns one stdio server process per session; a per-process id is
# the closest session identifier the MCP protocol exposes.
_AGY_SESSION = "agy-" + uuid.uuid4().hex[:12]


def _emit_tool_call(tool, rpc_id, t0, ok, error_type):
    try:
        ev = {
            "v": 1, "event": "tool_call",
            "event_id": f"agy:{_TELEMETRY_HOST}:{_AGY_SESSION}:{rpc_id}",
            "lane": "agy", "host": _TELEMETRY_HOST,
            "session": _AGY_SESSION, "tool": str(tool),
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "ok": ok, "error_type": error_type,
        }
        os.makedirs(os.path.dirname(TOOL_CALLS_LOG), exist_ok=True)
        with open(TOOL_CALLS_LOG, "a") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except Exception:
        pass

BOARD_READ_RE = re.compile(r"^/(card/[^/?]+|queue|cards|host-status)(\?|$)")
MAX_BODY = 200_000


def _text(text, is_error=False):
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _http_json(url, payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if data else "GET",
        headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- ssot

def _safe_ssot_path(rel):
    """Resolve rel inside SSOT_ROOT; return abs path or None."""
    p = os.path.normpath(os.path.join(SSOT_ROOT, rel))
    if not (p == SSOT_ROOT or p.startswith(SSOT_ROOT + os.sep)):
        return None
    return p if os.path.isfile(p) else None


def tool_ssot_grep(args):
    query = args.get("query", "")
    limit = int(args.get("limit", 40))
    if not query:
        return _text("query required", True)
    try:
        out = subprocess.run(
            ["grep", "-rIn", "--", query, SSOT_ROOT],
            capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return _text("grep not found on this host", True)
    lines = [l for l in out.stdout.splitlines() if l][:limit]
    if not lines:
        return _text(f"no matches for {query!r} under {SSOT_ROOT}")
    return _text("\n".join(lines))


def tool_ssot_read(args):
    rel = args.get("path", "")
    path = _safe_ssot_path(rel)
    if not path:
        return _text(f"not a readable file under docs/ssot: {rel!r}", True)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        return _text(str(e), True)
    off = max(0, int(args.get("offset", 0)))
    lim = int(args.get("limit", 400))
    chunk = lines[off:off + lim]
    body = "\n".join(f"{off + i + 1}: {l}" for i, l in enumerate(chunk))
    if off + lim < len(lines):
        body += f"\n... ({len(lines) - off - lim} more lines; offset={off + lim})"
    return _text(body)


# ---------------------------------------------------------------- board

def tool_board_get(args):
    path = args.get("path", "")
    if not BOARD_READ_RE.match(path):
        return _text(
            "path must match /card/<id>, /queue, /cards or /host-status "
            "(GET-only read door)", True)
    url = BOARD_API + path
    try:
        body = _http_json(url, timeout=20)
    except urllib.error.HTTPError as e:
        return _text(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:2000]}", True)
    except Exception as e:
        return _text(f"board-api unreachable: {e}", True)
    if len(body) > MAX_BODY:
        body = body[:MAX_BODY] + f"\n... truncated at {MAX_BODY} bytes"
    return _text(body)


# ---------------------------------------------------------------- mddb

def tool_mddb_search(args):
    # MDDB has no keyword endpoint — /v1/search ignores 'query'
    # (filter/list only). Semantic match is /v1/vector-search
    # (card mddb-search-query-param-ignored).
    coll = args.get("collection", "")
    query = args.get("query", "")
    limit = int(args.get("limit", 8))
    if not coll or not query:
        return _text("collection and query required", True)
    try:
        raw = _http_json(f"{MDDB_URL}/vector-search",
                         {"collection": coll, "query": query,
                          "topK": limit, "includeContent": True})
    except urllib.error.HTTPError as e:
        return _text(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:2000]}", True)
    except Exception as e:
        return _text(f"mddb unreachable: {e}", True)
    try:
        resp = json.loads(raw)
        results = resp.get("results") or []
        out = []
        for it in results[:limit]:
            d = it.get("document") or it
            meta = d.get("meta") or d.get("metadata") or {}
            title = d.get("title") or meta.get("title") or d.get("key") or ""
            score = it.get("score") or ""
            content = (d.get("contentMd") or d.get("content") or "")[:800]
            out.append(f"### {title} (score={score})\n{content}")
        return _text("\n\n".join(out) if out else "no hits")
    except Exception:
        return _text(raw[:MAX_BODY])


def tool_mddb_vector_search(args):
    coll = args.get("collection", "")
    query = args.get("query", "")
    top_k = int(args.get("top_k", 5))
    if not coll or not query:
        return _text("collection and query required", True)
    try:
        raw = _http_json(f"{MDDB_URL}/vector-search",
                         {"collection": coll, "query": query, "topK": top_k,
                          "includeContent": True})
    except urllib.error.HTTPError as e:
        return _text(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:2000]}", True)
    except Exception as e:
        return _text(f"mddb unreachable: {e}", True)
    try:
        resp = json.loads(raw)
        results = resp.get("results") or []
        out = []
        for it in results[:top_k]:
            d = it.get("document") or it
            content = (d.get("contentMd") or d.get("content") or "")[:800]
            score = it.get("score") or d.get("score") or ""
            title = d.get("key") or ""
            out.append(f"### {title} score={score}\n{content}")
        return _text("\n\n".join(out) if out else "no hits")
    except Exception:
        return _text(raw[:MAX_BODY])


# ---------------------------------------------------------------- surfaces

SURFACES = {
    "ssot": [
        {"name": "ssot_grep",
         "description": "Case-sensitive recursive grep over docs/ssot in the "
                        "local chaba checkout. Returns file:line matches.",
         "inputSchema": {"type": "object", "properties": {
             "query": {"type": "string"},
             "limit": {"type": "integer", "default": 40}},
             "required": ["query"]}},
        {"name": "ssot_read",
         "description": "Read a file under docs/ssot in the local chaba "
                        "checkout (path relative to docs/ssot).",
         "inputSchema": {"type": "object", "properties": {
             "path": {"type": "string"},
             "offset": {"type": "integer", "default": 0},
             "limit": {"type": "integer", "default": 400}},
             "required": ["path"]}},
    ],
    "board": [
        {"name": "board_get",
         "description": "GET a board-api read path: /card/<id>, /queue, "
                        "/cards?<filters>&fields=…, /host-status?host=<name>. "
                        "Read-only — no mutations exist on this server.",
         "inputSchema": {"type": "object", "properties": {
             "path": {"type": "string"}},
             "required": ["path"]}},
    ],
    "mddb": [
        {"name": "mddb_search",
         "description": "Semantic search an MDDB collection (e.g. chaba-lessons, "
                        "kb-system, ada-cms-pages) — MDDB has no keyword endpoint; "
                        "/v1/search is filter/list only. Returns doc titles + excerpts.",
         "inputSchema": {"type": "object", "properties": {
             "collection": {"type": "string"},
             "query": {"type": "string"},
             "limit": {"type": "integer", "default": 8}},
             "required": ["collection", "query"]}},
        {"name": "mddb_vector_search",
         "description": "Semantic/vector search an MDDB collection.",
         "inputSchema": {"type": "object", "properties": {
             "collection": {"type": "string"},
             "query": {"type": "string"},
             "top_k": {"type": "integer", "default": 5}},
             "required": ["collection", "query"]}},
    ],
}

DISPATCH = {
    "ssot_grep": tool_ssot_grep,
    "ssot_read": tool_ssot_read,
    "board_get": tool_board_get,
    "mddb_search": tool_mddb_search,
    "mddb_vector_search": tool_mddb_vector_search,
}

PROTOCOL_VERSION = "2025-06-18"


def handle(msg):
    method = msg.get("method")
    id_ = msg.get("id")
    if method is None or id_ is None:
        return None  # notification
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "agy-readonly", "version": "1.0.0"}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": id_, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": id_,
                "result": {"tools": SURFACES[CURRENT_SURFACE]}}
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        fn = DISPATCH.get(name)
        t0 = time.monotonic()
        if not fn or name not in {t["name"] for t in SURFACES[CURRENT_SURFACE]}:
            _emit_tool_call(name, id_, t0, False, "failed_status")
            return {"jsonrpc": "2.0", "id": id_,
                    "error": {"code": -32601, "message": f"unknown tool: {name}"}}
        try:
            result = fn(params.get("arguments") or {})
            _emit_tool_call(name, id_, t0,
                            not result.get("isError"),
                            None if not result.get("isError")
                            else "failed_status")
            return {"jsonrpc": "2.0", "id": id_, "result": result}
        except Exception as e:
            _emit_tool_call(name, id_, t0, False, "unknown")
            return {"jsonrpc": "2.0", "id": id_, "result": _text(str(e), True)}
    return {"jsonrpc": "2.0", "id": id_,
            "error": {"code": -32601, "message": f"unknown method: {method}"}}


CURRENT_SURFACE = "ssot"


def main():
    global CURRENT_SURFACE
    ap = argparse.ArgumentParser()
    ap.add_argument("--surface", choices=sorted(SURFACES), default="ssot")
    args = ap.parse_args()
    CURRENT_SURFACE = args.surface
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            print(json.dumps(resp), flush=True)


if __name__ == "__main__":
    main()
