#!/usr/bin/env python3
"""spend-hook.py — LiteLLM spend webhook receiver + OR panel JSON API (idc02).

POST /spend-event   X-Spend-Key auth; appends compact event to events.jsonl
GET  /or-panel.json Panel payload: SpendLogs 1h/24h per key x model, alias->served-leg
                    attribution 24h, OR credits
                    history, unexplained-credit delta, recent events. 30s cache.
GET  /healthz

State: ~/.local/state/litellm-spend/{events.jsonl,or-credits.jsonl}
Env:   SPEND_HOOK_TOKEN (required for POST; unset = accept all — dev only)
"""
from __future__ import annotations
import json, os, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATE = Path(os.environ.get("SPEND_HOOK_STATE",
    "~/.local/state/litellm-spend")).expanduser()
STATE.mkdir(parents=True, exist_ok=True)
EVENTS = STATE / "events.jsonl"
CREDITS = STATE / "or-credits.jsonl"
TOKEN = os.environ.get("SPEND_HOOK_TOKEN", "")
PORT = int(os.environ.get("SPEND_HOOK_PORT", "18001"))

KEEP = ("model", "model_id", "api_key", "call_type", "status", "spend",
        "total_tokens", "prompt_tokens", "completion_tokens", "startTime",
        "endTime", "response_time", "metadata", "exception")
META_KEEP = ("user_api_key_alias", "user_api_key_user_id", "requester_ip_address",
             "model_group", "deployment")

SQL_24H = """
SELECT coalesce(v.key_alias,'<master>'), s.model, count(*),
       round(sum(s.spend)::numeric,6), sum(s.total_tokens)
FROM "LiteLLM_SpendLogs" s
LEFT JOIN "LiteLLM_VerificationToken" v ON v.token = s.api_key
WHERE s."startTime" >= now() - interval '24 hours'
GROUP BY 1,2 ORDER BY 4 DESC;
"""
SQL_1H = SQL_24H.replace("'24 hours'", "'1 hour'")
SQL_OR_24H = """
SELECT round(sum(spend)::numeric,6) FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= now() - interval '24 hours'
  AND (model LIKE 'openrouter/%' OR api_base LIKE '%openrouter%');
"""
# Served-model attribution (card litellm-opencode-free-lane-cleanup-prune-61e43d):
# model_group = requested alias, model = actual upstream leg that served.
# Rows where they differ expose paid legs silently serving under free/alias
# names (e.g. or-free-gemma31b -> gemini/gemini-3.5-flash-lite, agent-local
# -> paid flash-lite) that lane metrics record as $0.
SQL_ALIAS_24H = """
SELECT coalesce(v.key_alias,'<master>'), s."model_group", s.model, count(*),
       round(sum(s.spend)::numeric,6), sum(s.total_tokens)
FROM "LiteLLM_SpendLogs" s
LEFT JOIN "LiteLLM_VerificationToken" v ON v.token = s.api_key
WHERE s."startTime" >= now() - interval '24 hours'
  AND s."model_group" IS NOT NULL
GROUP BY 1,2,3 ORDER BY 5 DESC;
"""


def psql(sql: str) -> list[list[str]]:
    out = subprocess.run(
        ["podman", "exec", "litellm-db", "psql", "-U", "litellm",
         "-d", "litellm", "-At", "-F", "|", "-c", sql],
        capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:300])
    return [l.split("|") for l in out.stdout.strip().splitlines() if l]


def tail_jsonl(path: Path, n: int) -> list[dict]:
    if not path.exists():
        return []
    lines = path.read_text(errors="replace").splitlines()[-n:]
    out = []
    for l in lines:
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return out


def build_panel() -> dict:
    rows24, rows1 = [], []
    try:
        for k, m, c, s, t in psql(SQL_24H):
            rows24.append({"key": k, "model": m, "calls": int(c or 0),
                           "spend_usd": float(s or 0), "tokens": int(t or 0)})
        for k, m, c, s, t in psql(SQL_1H):
            rows1.append({"key": k, "model": m, "calls": int(c or 0),
                          "spend_usd": float(s or 0), "tokens": int(t or 0)})
        or_gw_24h = float((psql(SQL_OR_24H)[0] or ["0"])[0] or 0)
        alias_rows = []
        for k, g, m, c, s, t in psql(SQL_ALIAS_24H):
            alias_rows.append({"key": k, "alias": g, "served": m,
                               "calls": int(c or 0),
                               "spend_usd": float(s or 0),
                               "tokens": int(t or 0)})
        db_err = None
    except Exception as e:
        db_err = str(e)
        or_gw_24h = None
        alias_rows = []

    credits_hist = tail_jsonl(CREDITS, 96)  # ~4d hourly
    credits = credits_hist[-1] if credits_hist else None
    unexplained = None
    if credits and len(credits_hist) >= 2 and or_gw_24h is not None:
        # find entry ~24h back
        cutoff = time.time() - 86400
        older = [c for c in credits_hist if c.get("ts", 0) <= cutoff]
        if older:
            d_usage = credits.get("usage", 0) - older[-1].get("usage", 0)
            unexplained = round(d_usage - or_gw_24h, 6)

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "db_error": db_err,
        "totals_24h": {"calls": sum(r["calls"] for r in rows24),
                       "spend_usd": round(sum(r["spend_usd"] for r in rows24), 6),
                       "tokens": sum(r["tokens"] for r in rows24)},
        "totals_1h": {"calls": sum(r["calls"] for r in rows1),
                      "spend_usd": round(sum(r["spend_usd"] for r in rows1), 6)},
        "by_key_model_24h": rows24,
        "by_key_model_1h": rows1,
        "by_alias_served_24h": alias_rows,
        "gateway_or_spend_24h": or_gw_24h,
        "or_credits": credits,
        "or_credits_history": credits_hist,
        "or_unexplained_24h": unexplained,
        "recent_events": tail_jsonl(EVENTS, 60),
    }


_cache = {"at": 0, "body": b""}


def panel_body() -> bytes:
    if time.time() - _cache["at"] > 30 or not _cache["body"]:
        _cache["body"] = json.dumps(build_panel(), indent=1).encode()
        _cache["at"] = time.time()
    return _cache["body"]


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _read_body(self, cap=4 * 1024 * 1024):
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            data = b""
            while True:
                line = self.rfile.readline(65536).strip()
                try:
                    size = int(line.split(b";")[0], 16)
                except ValueError:
                    break
                if size == 0:
                    while self.rfile.readline(65536).strip() not in (b"",):
                        pass
                    break
                chunk = self.rfile.read(size)
                data += chunk
                self.rfile.read(2)
                if len(data) > cap:
                    break
            return data[:cap]
        n = min(int(self.headers.get("Content-Length", 0) or 0), cap)
        return self.rfile.read(n) if n else b""

    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/healthz"):
            self._send(200, b'{"ok":true}')
        elif self.path.startswith("/or-panel.json"):
            try:
                self._send(200, panel_body())
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}).encode())
        else:
            self._send(404, b'{"error":"not found"}')

    def do_POST(self):
        if not self.path.startswith("/spend-event"):
            self._send(404); return
        if TOKEN and self.headers.get("X-Spend-Key") != TOKEN:
            self._send(403, b'{"error":"bad token"}'); return
        try:
            payload = json.loads(self._read_body() or b"{}")
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}).encode()); return
        events = payload if isinstance(payload, list) else [payload]
        n = 0
        with EVENTS.open("a") as f:
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                meta = ev.get("metadata") or {}
                slim = {k: ev[k] for k in KEEP if k in ev}
                slim["metadata"] = {k: meta[k] for k in META_KEEP if k in meta}
                slim["recv_at"] = round(time.time(), 3)
                f.write(json.dumps(slim, default=str)[:4096] + "\n")
                n += 1
        self._send(200, json.dumps({"ok": True, "events": n}).encode())


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=lambda: None, daemon=True).start()
    print(f"spend-hook on 127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()
