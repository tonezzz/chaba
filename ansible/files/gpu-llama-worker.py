#!/usr/bin/env python3
"""OpenAI-compatible llama worker for the tony-dell GPU queue.

Restores the contract at 100.75.102.88:8008 that gpu-queue-processor expects
(env GPU_LLAMA_URL=http://100.75.102.88:8008). The original dedicated worker
is gone; tony-omen still has a GPU-backed ollama on 127.0.0.1:11434, so this
shim forwards chat-completion requests there and aliases the model names the
orchestrator hardcodes. stdlib only, no extra Python packages.
"""

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND_HOST = os.environ.get("GPU_WORKER_HOST", "100.75.102.88")
BIND_PORT = int(os.environ.get("GPU_WORKER_PORT", "8008"))
UPSTREAM = os.environ.get("GPU_WORKER_UPSTREAM", "http://127.0.0.1:11434")
UPSTREAM_CHAT = UPSTREAM + "/v1/chat/completions"
TIMEOUT = int(os.environ.get("GPU_WORKER_TIMEOUT", "120"))

# The processor hardcodes Phi-3-mini-4k-instruct-q4; yomi submits
# qwen2.5:7b-instruct. Map both onto models that exist in local ollama.
# 2026-12-05 zoo dedupe removed qwen2.5:7b — alias now lands on
# llama3.2:3b (surviving GPU-fast chat model; litellm chain tail).
MODEL_ALIASES = {
    "Phi-3-mini-4k-instruct-q4": "phi3:latest",
    "qwen2.5:7b-instruct": "llama3.2:3b",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "gpu-llama-worker/1.0"

    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _raw(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/health", "/api/health"):
            self._json(200, {"status": "ok", "worker": "gpu-llama-worker",
                             "upstream": UPSTREAM})
        elif self.path.startswith("/v1/models"):
            self._json(200, {
                "object": "list",
                "data": [{"id": k, "object": "model"} for k in MODEL_ALIASES],
            })
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path not in ("/", "/v1/chat/completions"):
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception as exc:
            self._json(400, {"error": "invalid JSON: %s" % exc})
            return

        if "model" in payload:
            payload["model"] = MODEL_ALIASES.get(payload["model"], payload["model"])

        request = urllib.request.Request(
            UPSTREAM_CHAT,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as upstream:
                self._raw(upstream.status, upstream.read())
        except urllib.error.HTTPError as exc:
            self._raw(exc.code, exc.read())
        except Exception as exc:
            self._json(502, {"error": "upstream ollama failed: %s" % exc})

    def log_message(self, fmt, *args):
        # Keep the journal quiet; health/errors are visible via upstream logs.
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer((BIND_HOST, BIND_PORT), Handler)
    server.serve_forever()
