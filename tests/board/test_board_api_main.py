"""Regression tests for board-api.py __main__ argv handling
(card board-api-argv-handling-and-cli-shadow-fallback, OPS-2054).

2026-12-07: `board-api.py --help` on macbook fell through to
serve_forever — __main__ only checked --selftest — and bound a REAL
listener on 127.0.0.1:8787 serving that checkout's stale cards.json.
board-cli's loopback default then hit the shadow and got a 400 it
could not distinguish from a genuine error.

Covers: -h/--help/--version print and exit 0 without binding; --selftest
still runs; ANY other argument exits nonzero before binding; a bind
failure (port already owned) exits nonzero with a clean message — and
every refused/flag path stays side-effect free (no sentinel write, no
watchdog threads, no alert drain).
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_main", REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestBoardApiMain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def _run(self, argv, **patches):
        """Drive mod.main() with argv; returns (rc, stdout, stderr).
        BoardAPIHTTPServer/_selftest/_drain_watchdog_alerts are mocked
        by default so no real bind, smoke run, or alert post happens."""
        out, err = io.StringIO(), io.StringIO()
        defaults = {
            "BoardAPIHTTPServer": mock.MagicMock(name="srv_cls"),
            "_selftest": mock.MagicMock(name="_selftest"),
            "_drain_watchdog_alerts": mock.MagicMock(
                name="_drain_watchdog_alerts"),
            "_lock_watchdog_loop": mock.MagicMock(
                name="_lock_watchdog_loop"),
        }
        defaults.update(patches)
        with mock.patch.object(sys, "argv", ["board-api.py", *argv]), \
                contextlib.ExitStack() as stack:
            for name, val in defaults.items():
                stack.enter_context(mock.patch.object(self.mod, name, val))
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                rc = self.mod.main()
        return rc, out.getvalue(), err.getvalue(), defaults

    # -- flag handling: print + exit 0, never bind --------------------

    def test_help_exits_zero_without_binding(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                rc, out, err, d = self._run([flag])
                self.assertEqual(rc, 0)
                self.assertIn("Usage:", out)
                self.assertIn("8787", out)
                d["BoardAPIHTTPServer"].assert_not_called()
                d["_selftest"].assert_not_called()

    def test_version_exits_zero_without_binding(self):
        for flag in ("-V", "--version"):
            with self.subTest(flag=flag):
                rc, out, err, d = self._run([flag])
                self.assertEqual(rc, 0)
                self.assertIn("board-api", out)
                d["BoardAPIHTTPServer"].assert_not_called()

    def test_help_wins_over_stray_args(self):
        rc, out, err, d = self._run(["--bogus", "--help"])
        self.assertEqual(rc, 0)
        self.assertIn("Usage:", out)
        d["BoardAPIHTTPServer"].assert_not_called()

    def test_selftest_still_runs(self):
        rc, out, err, d = self._run(["--selftest"])
        self.assertEqual(rc, 0)
        d["_selftest"].assert_called_once()
        d["BoardAPIHTTPServer"].assert_not_called()

    # -- stray args: nonzero exit, never bind -------------------------

    def test_stray_arg_refused_before_bind(self):
        for argv in (["--help-me"], ["bogus"], ["serve", "extra"]):
            with self.subTest(argv=argv):
                rc, out, err, d = self._run(argv)
                self.assertEqual(rc, 2)
                self.assertIn("unknown argument", err)
                self.assertIn("Usage:", err)
                d["BoardAPIHTTPServer"].assert_not_called()
                d["_selftest"].assert_not_called()
                d["_drain_watchdog_alerts"].assert_not_called()

    # -- port already owned: clean refusal, no traceback, no side FX --

    def test_bind_failure_refused_cleanly(self):
        cls = mock.MagicMock(name="srv_cls")
        cls.side_effect = OSError(98, "Address already in use")
        with tempfile.TemporaryDirectory() as td:
            sentinel = Path(td) / "sentinel"
            rc, out, err, d = self._run(
                [], BoardAPIHTTPServer=cls,
                LOCK_REPO_SENTINEL=sentinel)
        self.assertEqual(rc, 1)
        self.assertIn("cannot bind", err)
        self.assertIn("already owned", err)
        self.assertNotIn("Traceback", err)
        # bind-first ordering: a refused start is completely inert
        self.assertFalse(sentinel.exists())
        d["_drain_watchdog_alerts"].assert_not_called()

    # -- clean argv: binds then serves --------------------------------

    def test_no_args_binds_and_serves(self):
        srv = mock.MagicMock(name="srv_instance")
        cls = mock.MagicMock(name="srv_cls", return_value=srv)
        with tempfile.TemporaryDirectory() as td:
            sentinel = Path(td) / "sentinel"
            rc, out, err, d = self._run(
                [], BoardAPIHTTPServer=cls,
                LOCK_REPO_SENTINEL=sentinel)
            self.assertEqual(rc, 0)
            cls.assert_called_once()
            self.assertEqual(cls.call_args.args[0],
                             ("127.0.0.1", self.mod.PORT))
            srv.serve_forever.assert_called_once()
            # side effects ran only after a successful bind
            self.assertTrue(sentinel.exists())
            d["_drain_watchdog_alerts"].assert_called_once()


if __name__ == "__main__":
    unittest.main()
