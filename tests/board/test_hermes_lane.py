#!/usr/bin/env python3
"""Unit tests for the Hermes v2 surgical lesson-polish MCP/pilot and the
bounded executor=hermes lane wiring (OPS-1477)."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HermesShadowMcpV2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mcp = _load(
            "hermes_lesson_polish_mcp",
            REPO / "scripts" / "bench" / "hermes_lesson_polish_mcp.py",
        )
        cls.pilot = _load(
            "hermes_lesson_polish_pilot",
            REPO / "scripts" / "bench" / "hermes-lesson-polish-pilot.py",
        )

    def _setup_seed(self, tmpdir: Path, lesson: dict):
        seed_f = tmpdir / "seed.json"
        state_f = tmpdir / "state.json"
        log_f = tmpdir / "calls.jsonl"
        seed_f.write_text(json.dumps({"lessons": [lesson]}, ensure_ascii=False))
        self.mcp.SEED_FILE = seed_f
        self.mcp.STATE_FILE = state_f
        self.mcp.CALL_LOG = log_f
        self.mcp._seed_mtime = None
        return state_f

    def test_insert_pointer_before_mediawiki_thai(self):
        body = "Intro line.\n\n=== ไทย ===\nสรุปภาษาไทย"
        out, before_thai = self.mcp.insert_pointer_text(
            body, "SSOT pointer: see docs/ssot/infrastructure/ssot.devnest-lanes.yml"
        )
        self.assertTrue(before_thai)
        self.assertIn("สรุปภาษาไทย", out)
        self.assertLess(out.index("SSOT pointer:"), out.index("=== ไทย ==="))

    def test_insert_pointer_before_h3_thai(self):
        body = "<p>Intro</p>\n<h3>ไทย</h3>\n<p>สรุป</p>"
        out, before_thai = self.mcp.insert_pointer_text(
            body, "ada-nest series — hub: ada-nest-map"
        )
        self.assertTrue(before_thai)
        self.assertLess(out.index("ada-nest-map"), out.index("<h3>ไทย</h3>"))

    def test_touch_meta_leaves_content_byte_identical_and_validates(self):
        with tempfile.TemporaryDirectory() as td:
            body = "Important verdict with SSOT ref.\n\n=== ไทย ===\nภาษาไทยครบ"
            lesson = {
                "slug": "lesson-r1-test",
                "topic": "test-topic",
                "level": "working",
                "next_review": "2020-01-01",
                "content": body,
            }
            self._setup_seed(Path(td), lesson)

            bad_lvl = self.mcp._exec_tool("lesson_touch_meta", {
                "slug": "lesson-r1-test", "level": "invalid",
                "next_review": "2027-02-01", "summary": "bad",
            })
            self.assertFalse(bad_lvl["ok"])

            bad_date = self.mcp._exec_tool("lesson_touch_meta", {
                "slug": "lesson-r1-test", "level": "working",
                "next_review": "not-a-date", "summary": "bad",
            })
            self.assertFalse(bad_date["ok"])

            ok = self.mcp._exec_tool("lesson_touch_meta", {
                "slug": "lesson-r1-test", "level": "working",
                "next_review": "2027-02-01", "summary": "bump overdue",
            })
            self.assertTrue(ok["ok"])
            self.assertEqual(
                self.mcp._lessons["lesson-r1-test"]["content"], body)
            self.assertFalse(
                self.mcp._lessons["lesson-r1-test"]["shadow_body_edited"])

    def test_build_prompt_gates_r3_r4_off_for_r1_only(self):
        lesson = {"slug": "lesson-x", "topic": "sample"}
        p = self.pilot.build_prompt(
            lesson, ["R1:overdue"], "2026-12-29", "2027-01-19")
        self.assertIn("lesson_touch_meta", p)
        self.assertIn("Do NOT call `lesson_insert_pointer`", p)
        self.assertNotIn("ada-nest-map", p)

    def test_verify_run_rejects_unsolicited_pointer_on_r1_only(self):
        audit_one = self.pilot._load_audit_one(REPO / "scripts")
        body = "Note mentioning SSOT docs.\n\n=== ไทย ===\nสรุป"
        lesson = {
            "slug": "lesson-r1-only",
            "topic": "demo",
            "level": "working",
            "next_review": "2026-12-01",
            "content": body,
        }
        # Unsolicited pointer edit must FAIL
        bad_ver = self.pilot.verify_run(
            lesson,
            calls=[
                {"tool": "lesson_get", "args": {"slug": "lesson-r1-only"}, "result": {"ok": True}},
                {"tool": "lesson_touch_meta", "args": {"slug": "lesson-r1-only"}, "result": {"ok": True}},
                {"tool": "lesson_insert_pointer", "args": {"slug": "lesson-r1-only"}, "result": {"ok": True}},
            ],
            after_rec={
                "slug": "lesson-r1-only", "topic": "demo", "level": "working",
                "next_review": "2027-01-19",
                "content": body + "\n\nada-nest series — hub: ada-nest-map\n",
                "shadow_updated": True,
            },
            audit_one=audit_one, today="2026-12-29", max_next_review="2027-03-31",
        )
        self.assertFalse(bad_ver["no_unsolicited_body_edit"])
        self.assertFalse(bad_ver["pass"])

        # Metadata-only touch must PASS
        ok_ver = self.pilot.verify_run(
            lesson,
            calls=[
                {"tool": "lesson_get", "args": {"slug": "lesson-r1-only"}, "result": {"ok": True}},
                {"tool": "lesson_touch_meta", "args": {"slug": "lesson-r1-only"}, "result": {"ok": True}},
            ],
            after_rec={
                "slug": "lesson-r1-only", "topic": "demo", "level": "working",
                "next_review": "2027-01-19", "content": body,
                "shadow_updated": True,
            },
            audit_one=audit_one, today="2026-12-29", max_next_review="2027-03-31",
        )
        self.assertTrue(ok_ver["no_unsolicited_body_edit"])
        self.assertTrue(ok_ver["pass"])


class HermesExecutorWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos", REPO / "scripts" / "board" / "dispatch_repos.py")
        cls.ra = _load("runner_agent", REPO / "scripts" / "board" / "runner-agent.py")

    def test_hermes_in_executor_sets(self):
        self.assertIn("hermes", self.dr.EXECUTORS)
        self.assertEqual(self.dr.LANE_EXECUTORS.get("hermes"), "hermes")
        self.assertIn("hermes", self.ra.EXECUTORS)

    def test_claimable_fails_closed_when_disabled(self):
        saved_lanes = self.ra.HERMES_LANES
        saved_avail = self.ra.hermes_available
        try:
            card = {
                "id": "ops-1477-test",
                "column": "backlog",
                "action": {"type": "dispatch", "status": "queued", "executor": "hermes"},
            }
            self.ra.HERMES_LANES = False
            self.ra.hermes_available = lambda: True
            typ, reason = self.ra._claimable(card)
            self.assertEqual(typ, "")
            self.assertIn("HERMES_LANES=0", reason)

            self.ra.HERMES_LANES = True
            self.ra.hermes_available = lambda: False
            typ, reason = self.ra._claimable(card)
            self.assertEqual(typ, "")
            self.assertIn("no hermes CLI", reason)

            self.ra.hermes_available = lambda: True
            typ, reason = self.ra._claimable(card)
            self.assertEqual(typ, "dispatch")
            self.assertEqual(reason, "")
            self.assertEqual(self.ra.claim_executor(card), "hermes")
        finally:
            self.ra.HERMES_LANES = saved_lanes
            self.ra.hermes_available = saved_avail

    def test_finish_hermes_lane_reads_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            tdir = fake_home / ".local/share/devin-dispatch/tasks/t1"
            tdir.mkdir(parents=True)
            (tdir / "meta.json").write_text(json.dumps({"executor": "hermes"}))
            orig_home = Path.home
            try:
                Path.home = staticmethod(lambda: fake_home)
                # missing verdict.json
                may_merge, notes = self.ra.finish_hermes_lane("c1", {"tid": "t1"}, {})
                self.assertFalse(may_merge)
                self.assertIn("no verdict.json", notes[0])

                # ok: true
                (tdir / "verdict.json").write_text(json.dumps({
                    "ok": True, "mode": "shadow", "passed": 6, "total": 6,
                    "upserted": 0, "model": "gemini-3.5-flash-lite",
                }))
                may_merge, notes = self.ra.finish_hermes_lane("c1", {"tid": "t1"}, {})
                self.assertFalse(may_merge)
                self.assertIn("hermes pass (shadow): 6/6 passed", notes[0])

                # ok: false
                (tdir / "verdict.json").write_text(json.dumps({
                    "ok": False, "mode": "shadow", "passed": 5, "total": 6,
                    "upserted": 0, "model": "gemini-3.5-flash-lite",
                }))
                may_merge, notes = self.ra.finish_hermes_lane("c1", {"tid": "t1"}, {})
                self.assertFalse(may_merge)
                self.assertIn("hermes fail (shadow): 5/6 passed", notes[0])
            finally:
                Path.home = orig_home


if __name__ == "__main__":
    unittest.main()
