"""Unit tests for gmail-token-watch — probe classification + findings.

The watch's value is in NOT false-alerting: a dead refresh grant must
classify token-dead, a transport/5xx failure must stay probe-error (a
Google blip is not a dead token), and the consent-age check must honor
the durable marker. Alert dedup/recovery is exercised live against a
stub board-api; here we cover the check pipeline with --no-alert.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "gmail-token-watch.py"

spec = importlib.util.spec_from_file_location("gmail_token_watch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["gmail_token_watch"] = mod
spec.loader.exec_module(mod)


class _Stub(BaseHTTPRequestHandler):
    mode = "ok"

    def _reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        if _Stub.mode == "dead":
            self._reply(400, {"error": "invalid_grant"})
        elif _Stub.mode == "http500":
            self._reply(500, {"error": "backendError"})
        else:
            self._reply(200, {"access_token": "stub", "expires_in": 3600})

    def do_GET(self):
        if _Stub.mode == "api401":
            self._reply(401, {"error": "unauthorized"})
        else:
            self._reply(200, {"emailAddress": "t@gmail.com",
                              "messagesTotal": 1})

    def log_message(self, *a):
        pass


def run_stub(mode):
    _Stub.mode = mode
    srv = HTTPServer(("127.0.0.1", 0), _Stub)
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def make_token(path: Path, **kw):
    env = {"client_id": "c", "client_secret": "s",
           "refresh_token": "r"}
    env.update(kw)
    path.write_text(json.dumps(env))
    return env


class Probe(unittest.TestCase):
    def test_refresh_ok_profile_ok(self):
        srv, base = run_stub("ok")
        try:
            old = mod.GMAIL_PROFILE
            mod.GMAIL_PROFILE = base + "/profile"
            try:
                cond, detail = mod.probe(
                    {"client_id": "c", "client_secret": "s",
                     "refresh_token": "r", "token_uri": base + "/token"})
            finally:
                mod.GMAIL_PROFILE = old
            self.assertIsNone(cond)
            self.assertIn("t@gmail.com", detail)
        finally:
            srv.shutdown()

    def test_invalid_grant_is_token_dead(self):
        srv, base = run_stub("dead")
        try:
            cond, detail = mod.probe(
                {"client_id": "c", "client_secret": "s",
                 "refresh_token": "r", "token_uri": base + "/token"})
            self.assertEqual(cond, "token-dead")
            self.assertIn("invalid_grant", detail)
        finally:
            srv.shutdown()

    def test_token_endpoint_500_is_probe_error_not_dead(self):
        srv, base = run_stub("http500")
        try:
            cond, _ = mod.probe(
                {"client_id": "c", "client_secret": "s",
                 "refresh_token": "r", "token_uri": base + "/token"})
            self.assertEqual(cond, "probe-error")
        finally:
            srv.shutdown()

    def test_profile_401_is_token_dead(self):
        srv, base = run_stub("api401")
        try:
            old = mod.GMAIL_PROFILE
            mod.GMAIL_PROFILE = base + "/profile"
            try:
                cond, _ = mod.probe(
                    {"client_id": "c", "client_secret": "s",
                     "refresh_token": "r", "token_uri": base + "/token"})
            finally:
                mod.GMAIL_PROFILE = old
            self.assertEqual(cond, "token-dead")
        finally:
            srv.shutdown()

    def test_unreachable_endpoint_is_probe_error(self):
        # Port 1 is never listening — transport failure must not be
        # reported as a dead token.
        cond, _ = mod.probe(
            {"client_id": "c", "client_secret": "s",
             "refresh_token": "r",
             "token_uri": "http://127.0.0.1:1/token"})
        self.assertEqual(cond, "probe-error")


class FindingsPipeline(unittest.TestCase):
    def _run(self, argv_extra):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            argv = ["gmail-token-watch.py",
                    "--state", str(Path(td) / "state.json"),
                    "--durable-marker", str(Path(td) / "durable"),
                    "--no-alert"] + argv_extra
            old_argv = sys.argv
            sys.argv = argv
            try:
                with redirect_stdout(buf):
                    rc = mod.main()
            finally:
                sys.argv = old_argv
        return rc, buf.getvalue()

    def test_missing_token_file(self):
        with tempfile.TemporaryDirectory() as td:
            rc, out = self._run(["--token-file",
                                 str(Path(td) / "nope.json")])
        self.assertEqual(rc, 0)
        self.assertIn("ALERT token-missing", out)

    def test_aging_fires_and_durable_marker_silences(self):
        srv, base = run_stub("ok")
        try:
            old = mod.GMAIL_PROFILE
            mod.GMAIL_PROFILE = base + "/profile"
            with tempfile.TemporaryDirectory() as td:
                tok = Path(td) / "tok.json"
                env = make_token(tok, token_uri=base + "/token")
                # age the file past the 5d default
                old_mt = tok.stat().st_mtime
                import os
                os.utime(tok, (old_mt - 6 * 86400,) * 2)
                rc, out = self._run(["--token-file", str(tok)])
                self.assertIn("ALERT token-aging", out)
                self.assertNotIn("ok — gmail token", out)
                # durable env suppresses the age check entirely
                os.environ["GMAIL_TOKEN_DURABLE"] = "1"
                try:
                    rc, out = self._run(["--token-file", str(tok)])
                finally:
                    del os.environ["GMAIL_TOKEN_DURABLE"]
                self.assertIn("ok — gmail token refreshes", out)
                self.assertNotIn("ALERT", out)
        finally:
            mod.GMAIL_PROFILE = old
            srv.shutdown()

    def test_green_run_prints_ok(self):
        srv, base = run_stub("ok")
        try:
            old = mod.GMAIL_PROFILE
            mod.GMAIL_PROFILE = base + "/profile"
            with tempfile.TemporaryDirectory() as td:
                tok = Path(td) / "tok.json"
                make_token(tok, token_uri=base + "/token")
                rc, out = self._run(["--token-file", str(tok)])
            self.assertEqual(rc, 0)
            self.assertIn("ok — gmail token refreshes + profile ok", out)
        finally:
            mod.GMAIL_PROFILE = old
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
