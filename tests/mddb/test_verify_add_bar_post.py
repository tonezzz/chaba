#!/usr/bin/env python3
"""Offline unit tests for scripts/mddb/verify-add-bar-post.py —
the FAIL-verdict wake suppression added 2026-12-28 (card
mddb-embed-throughput-idc03-spec-gap burned ~14 dispatches
re-declaring not-done while its close-path decision request sat
open).

Loads the script via importlib (module-level constants bind at import,
but wake()/unresolved_requests() take the api URL per-call so one load
serves every case). board-api is stubbed with a local HTTP server that
records POST /action payloads; GET /card/<id> returns a canned card.
verify-add-bar.py is never executed — wake() is driven directly.

No network beyond 127.0.0.1, no board writes.
"""

from __future__ import annotations

import importlib.util
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

POSTER = (Path(__file__).resolve().parents[2] / "scripts" / "mddb"
          / "verify-add-bar-post.py")


def load_poster():
    spec = importlib.util.spec_from_file_location(
        "verify_add_bar_post", POSTER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BoardStub(BaseHTTPRequestHandler):
    """Minimal board-api: GET /card/<id> -> canned card; POST /action
    -> recorded. Anything else 404s."""

    card: dict = {}
    actions: list = []

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path.startswith("/card/"):
            self._send(200, {"ok": True, "card": self.card})
        else:
            self._send(404, {"ok": False})

    def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path == "/action":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                payload = {}
            type(self).actions.append(payload)
            self._send(200, {"ok": True})
        else:
            self._send(404, {"ok": False})

    def log_message(self, *args):  # keep test output clean
        pass


class StubServer:
    def __enter__(self):
        BoardStub.card = {}
        BoardStub.actions = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), BoardStub)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.port}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


CARD_REVIEW = {
    "id": "test-card",
    "column": "review",
    "requests": [
        {"id": "r-open", "ask": "pick a path", "status": "open"},
        {"id": "r-ans", "ask": "old ask", "status": "answered",
         "answer": "done"},
        {"id": "r-closed", "ask": "older", "status": "closed"},
    ],
}


class UnresolvedRequestsTest(unittest.TestCase):
    def setUp(self):
        self.mod = load_poster()

    def test_open_and_missing_status_count_unresolved(self):
        card = {"requests": [
            {"id": "a", "status": "open"},
            {"id": "b"},                      # no status -> unresolved
            {"id": "c", "status": "answered"},
            {"id": "d", "status": "closed"},
            "not-a-dict",
        ]}
        got = [r["id"] for r in self.mod.unresolved_requests(card)]
        self.assertEqual(got, ["a", "b"])

    def test_no_requests_is_clean(self):
        self.assertEqual(self.mod.unresolved_requests({}), [])
        self.assertEqual(
            self.mod.unresolved_requests({"requests": None}), [])


class WakeTest(unittest.TestCase):
    def setUp(self):
        self.mod = load_poster()

    def test_fail_with_open_request_skips_queue(self):
        with StubServer() as api:
            self.mod.wake(api, "test-card", verdict="FAIL",
                          card_state=dict(CARD_REVIEW))
            self.assertEqual(BoardStub.actions, [])

    def test_fail_with_only_resolved_requests_queues(self):
        card = dict(CARD_REVIEW)
        card["requests"] = [
            r for r in CARD_REVIEW["requests"]
            if r["status"] in ("answered", "closed")]
        with StubServer() as api:
            self.mod.wake(api, "test-card", verdict="FAIL",
                          card_state=card)
            self.assertEqual(len(BoardStub.actions), 1)
            self.assertEqual(BoardStub.actions[0].get("do"), "queue")

    def test_pass_with_open_request_still_queues(self):
        with StubServer() as api:
            self.mod.wake(api, "test-card", verdict="PASS",
                          card_state=dict(CARD_REVIEW))
            self.assertEqual(len(BoardStub.actions), 1)

    def test_fail_no_verdict_arg_keeps_legacy_behavior(self):
        # verdict="" (old callers) must not suppress — fail-open.
        with StubServer() as api:
            self.mod.wake(api, "test-card", card_state=dict(CARD_REVIEW))
            self.assertEqual(len(BoardStub.actions), 1)

    def test_done_card_never_queues_even_on_fail_open_request(self):
        card = dict(CARD_REVIEW)
        card["column"] = "done"
        with StubServer() as api:
            self.mod.wake(api, "test-card", verdict="FAIL",
                          card_state=card)
            self.assertEqual(BoardStub.actions, [])

    def test_fetch_failure_fails_open_to_queue(self):
        # GET /card returns a payload with no id -> get_card() -> None
        # -> wake() keeps legacy fail-open behavior and queues anyway.
        with StubServer() as api:
            BoardStub.card = {"column": "review"}  # no "id" key
            self.mod.wake(api, "test-card", verdict="FAIL")
            self.assertEqual(len(BoardStub.actions), 1)

    def test_live_fetch_path_suppresses(self):
        # card_state=None forces wake() to GET /card/<id> itself.
        with StubServer() as api:
            BoardStub.card = dict(CARD_REVIEW)
            self.mod.wake(api, "test-card", verdict="FAIL")
            self.assertEqual(BoardStub.actions, [])


if __name__ == "__main__":
    unittest.main()
