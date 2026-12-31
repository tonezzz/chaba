"""Tests for Phases 1-4: Fleet & Lanes panel upgrade + antigravity UI."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load(rel: str, name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BoardApiMetaAndExecutorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("scripts/board/board-api.py", "board_api_agy_ui_test")

    def test_do_ready_and_queue_view_roundtrip_meta(self):
        with tempfile.TemporaryDirectory() as td:
            ready_file = Path(td) / "ready-state.json"
            orig_file = self.api.READY_FILE
            orig_dir = self.api.READY_STATE_DIR
            orig_load_cards = self.api.load_cards
            self.api.READY_FILE = ready_file
            self.api.READY_STATE_DIR = Path(td)
            self.api.load_cards = lambda: {"cards": []}
            try:
                self.api.do_ready({
                    "host": "tony-dell",
                    "verdicts": {"c1": {"ok": True, "reason": ""}},
                    "active": [{"id": "c-run", "unit": "devin-task-c-run",
                                "at": 1700000000, "ex": "antigravity"}],
                    "meta": {
                        "cap": 2,
                        "remote_cap": 6,
                        "lanes": {
                            "antigravity": {
                                "ok": True,
                                "enabled": True,
                                "auth": "api_key",
                                "model": "gemini-4-hydrogen-high",
                            },
                            "claude": {
                                "ok": False,
                                "enabled": True,
                                "hold": True,
                            },
                        },
                    },
                })
                qv = self.api.queue_view()
                hb = qv["hosts"]["tony-dell"]
                self.assertEqual(hb["active"][0]["ex"], "antigravity")
                self.assertEqual(hb["meta"]["cap"], 2)
                self.assertTrue(hb["meta"]["lanes"]["antigravity"]["ok"])
                self.assertEqual(hb["meta"]["lanes"]["antigravity"]["auth"], "api_key")
                self.assertTrue(hb["meta"]["lanes"]["claude"]["hold"])
            finally:
                self.api.READY_FILE = orig_file
                self.api.READY_STATE_DIR = orig_dir
                self.api.load_cards = orig_load_cards

    def test_do_action_queue_executor_override(self):
        card = {
            "id": "pilot-agy",
            "column": "backlog",
            "spec": "do a tiny verified edit",
            "action": {"type": "dispatch", "status": "idle",
                       "executor_source": "queue"},
            "comms": [],
        }
        orig_warn = self.api.queue_starve_warn
        orig_uncl = self.api.queue_unclaimable_warn
        orig_col = self.api.queue_collision_warn
        orig_cls = self.api._apply_classify_at_queue
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.queue_collision_warn = lambda c: ""
        self.api._apply_classify_at_queue = lambda c, a: None
        try:
            self.api.do_action(card, "queue", "tony", executor="antigravity")
            self.assertEqual(card["action"]["status"], "queued")
            self.assertEqual(card["action"]["executor"], "antigravity")
            self.assertNotIn("executor_source", card["action"])
            self.assertTrue(any("executor pin -> antigravity" in m.get("text", "")
                                for m in card["comms"]))

            # Re-pin while already queued
            msg = self.api.do_action(card, "queue", "tony", executor="opencode")
            self.assertEqual(msg, "already queued")
            self.assertEqual(card["action"]["executor"], "opencode")

            with self.assertRaises(ValueError):
                self.api.do_action(card, "queue", "tony", executor="bogus-exec")
        finally:
            self.api.queue_starve_warn = orig_warn
            self.api.queue_unclaimable_warn = orig_uncl
            self.api.queue_collision_warn = orig_col
            self.api._apply_classify_at_queue = orig_cls


class RunnerAgentReadyMetaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ra = _load("scripts/board/runner-agent.py", "runner_agent_agy_ui_test")

    def test_verdict_pass_posts_meta_and_active_ex(self):
        m = self.ra
        posted = []
        saved = {k: getattr(m, k) for k in (
            "api", "READY_REPORT", "STATE_DIR", "AGY_LANES", "CLAUDE_LANES",
            "OPENCODE_LANES", "NLM_LANES", "CAP", "REMOTE_CAP",
            "agy_lane_ready", "claude_lane_ready", "claude_billing_hold",
            "opencode_bin", "nlm_available", "claimable",
            "executor_defer_reason", "gpu_preflight", "blocker_released",
            "_capacity_reason", "ratelimit_blocked_merged",
            "FLEET_BRAKE_ENABLED", "retry_gate",
        )}
        with tempfile.TemporaryDirectory() as td:
            m.STATE_DIR = Path(td)
            m.READY_REPORT = Path(td) / "ready.json"

            def fake_api(path, body=None):
                if path == "/cards":
                    return {"cards": [{"id": "c2", "column": "backlog",
                                       "action": {"status": "queued"}}]}
                posted.append((path, body))
                return {"ok": True}

            m.api = fake_api
            m.AGY_LANES = True
            m.CLAUDE_LANES = False
            m.OPENCODE_LANES = False
            m.NLM_LANES = False
            m.CAP = 3
            m.REMOTE_CAP = 6
            m.FLEET_BRAKE_ENABLED = False
            m.agy_lane_ready = lambda: True
            m.claude_lane_ready = lambda: False
            m.claude_billing_hold = lambda: ""
            m.opencode_bin = lambda: ""
            m.nlm_available = lambda: False
            m.claimable = lambda c: "dispatch"
            m.executor_defer_reason = lambda c: ""
            m.gpu_preflight = lambda c: ""
            m.blocker_released = lambda b: True
            m._capacity_reason = lambda st: ""
            m.ratelimit_blocked_merged = lambda: (set(), set(), set())
            m.retry_gate = lambda c: ""
            try:
                m.verdict_pass(
                    {"c1": {"unit": "devin-task-c1", "at": 100, "ex": "antigravity"}},
                )
            finally:
                for k, v in saved.items():
                    setattr(m, k, v)
        self.assertEqual(len(posted), 1)
        path, body = posted[0]
        self.assertEqual(path, "/ready")
        self.assertEqual(body["active"][0]["ex"], "antigravity")
        self.assertEqual(body["meta"]["cap"], 3)
        self.assertTrue(body["meta"]["lanes"]["antigravity"]["ok"])


class RenderBoard2AgyUiTest(unittest.TestCase):
    def test_board4_page_markers_and_js_syntax(self):
        rb2 = _load("scripts/render-board2.py", "render_board2_agy_ui_test")
        guard = _load("scripts/board/board-render-guard.py", "board_guard_agy_ui_test")
        html = (rb2.PAGE
                .replace("__B3__", "1")
                .replace("__B4__", "1")
                .replace("__B4_BLOCK__", rb2.B4_BLOCK_JS)
                .replace("__DATA__", "{}")
                .replace("__COLS__", "[]")
                .replace("__GEN__", "test")
                .replace("__VER__", "testver")
                .replace("__API__", "https://example.invalid")
                .replace("__POLL__", "30000")
                .replace("__ARCHIVE_URL__", "archive.html"))
        for needle in (
            ".ex-antigravity",
            '.col[data-col="doing"]:not(.collapsed):has(#fleet-panel)',
            "text-amber-300 whitespace-nowrap",
            "antigravity: ['✦', 'ex-antigravity']",
            "ex-pick",
            "data-exfilter",
            "dl.stats.days",
            "dl.would_deny",
            "function effExec(c)",
            "laneCell",
        ):
            self.assertIn(needle, html, f"missing expected marker: {needle}")
        for banned in guard.REMOVED_MARKERS["stacks/web/public/apps/board/index.html"]:
            self.assertNotIn(banned, html, f"removed marker leaked: {banned}")

        # Validate every inline <script> block with node --check
        scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", html, re.S)
        self.assertTrue(scripts)
        with tempfile.TemporaryDirectory() as td:
            for idx, js in enumerate(scripts):
                p = Path(td) / f"inline-{idx}.js"
                p.write_text(js, encoding="utf-8")
                r = subprocess.run(["node", "--check", str(p)],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"script {idx} syntax error:\n{r.stderr}")

    def test_ui_cdp_eval_syntax_and_help(self):
        script = REPO / "scripts" / "ops" / "ui-cdp-eval.mjs"
        self.assertTrue(script.is_file())
        chk = subprocess.run(["node", "--check", str(script)],
                             capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        hlp = subprocess.run(["node", str(script), "--help"],
                             capture_output=True, text=True)
        self.assertEqual(hlp.returncode, 0, hlp.stderr)
        self.assertIn("--board-preview", hlp.stdout)


if __name__ == "__main__":
    unittest.main()
