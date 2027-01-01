#!/usr/bin/env python3
"""Unit tests for the Hermes v2 surgical lesson-polish MCP/pilot and the
bounded executor=hermes lane wiring (OPS-1477)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["BOARD_API_COMMIT"] = "0"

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

    def test_finish_hermes_lane_surfaces_bounded_response(self):
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            tdir = fake_home / ".local/share/devin-dispatch/tasks/t2"
            tdir.mkdir(parents=True)
            (tdir / "meta.json").write_text(json.dumps({
                "executor": "hermes", "task_class": "summary"}))
            (tdir / "verdict.json").write_text(json.dumps({
                "ok": True, "mode": "bounded-live", "passed": 1,
                "total": 1, "upserted": 0,
                "model": "gemini-3.5-flash-lite",
            }))
            (tdir / "hermes_bounded_result.json").write_text(json.dumps({
                "response": "The lane gained bounded summary/extract classes.",
            }))
            orig_home = Path.home
            try:
                Path.home = staticmethod(lambda: fake_home)
                may_merge, notes = self.ra.finish_hermes_lane(
                    "c1", {"tid": "t2"}, {})
                self.assertFalse(may_merge)
                self.assertIn("hermes pass (bounded-live): 1/1", notes[0])
                self.assertTrue(any("hermes summary result:" in n and
                                    "bounded summary/extract" in n
                                    for n in notes))
            finally:
                Path.home = orig_home

    def test_start_hermes_lane_forwards_seed_and_max_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "home"
            fake_home.mkdir()
            fake_root = Path(td) / "repo"
            runner = fake_root / "scripts" / "hermes" / "hermes_lesson_polish_runner.py"
            runner.parent.mkdir(parents=True)
            runner.write_text("# stub\n")
            captured = []

            class FakeDr:
                @staticmethod
                def repos():
                    return {"chaba": {"path": str(fake_root)}}

            saved = (
                self.ra.HERMES_LANES,
                self.ra.hermes_available,
                self.ra.dr_module,
                self.ra.rt_launch,
            )
            orig_home = Path.home
            captured_env = []
            try:
                self.ra.HERMES_LANES = True
                self.ra.hermes_available = lambda: True
                self.ra.dr_module = lambda: FakeDr
                self.ra.rt_launch = lambda u, desc, shell, timeout_s=900, env=None: (
                    captured.append(shell) or captured_env.append(env) or ""
                )
                Path.home = staticmethod(lambda: fake_home)

                # Safe seed + max forwarded; seed cards NEVER live-upsert even if host env=1
                with mock.patch.dict(os.environ, {"HERMES_LIVE_UPSERT": "1"}):
                    u, tid, err = self.ra.start_hermes_lane({
                        "id": "hermes-canary-1",
                        "action": {
                            "type": "dispatch", "repo": "chaba",
                            "executor": "hermes", "task_class": "lesson_polish",
                            "hermes_seed_file": "evals/hermes-lesson-polish/seed-2026-12-29.json",
                            "hermes_max_lessons": 1,
                        },
                    }, "runner-hc1")
                self.assertEqual(err, "")
                self.assertEqual(u, "devin-task-hc1")
                self.assertEqual(tid, "hc1")
                self.assertIn("--seed-file evals/hermes-lesson-polish/seed-2026-12-29.json", captured[0])
                self.assertIn("--max-lessons 1", captured[0])
                self.assertIn("rc=$$?; echo $$rc >", captured[0])
                self.assertIn("exit_code", captured[0])
                self.assertEqual(captured_env[0], {"HERMES_LIVE_UPSERT": "0"})

                # Live card (no seed file) forwards HERMES_LIVE_UPSERT=1
                with mock.patch.dict(os.environ, {"HERMES_LIVE_UPSERT": "1"}):
                    u_live, tid_live, err_live = self.ra.start_hermes_lane({
                        "id": "lesson-polish-run",
                        "action": {
                            "type": "dispatch", "repo": "chaba",
                            "executor": "hermes", "task_class": "lesson_polish",
                        },
                    }, "runner-hl1")
                self.assertEqual(err_live, "")
                self.assertEqual(u_live, "devin-task-hl1")
                self.assertEqual(tid_live, "hl1")
                self.assertEqual(captured_env[1], {"HERMES_LIVE_UPSERT": "1"})

                # Traversal seed rejected
                u2, tid2, err2 = self.ra.start_hermes_lane({
                    "id": "hermes-bad-seed",
                    "action": {
                        "type": "dispatch", "repo": "chaba",
                        "executor": "hermes", "task_class": "lesson_polish",
                        "hermes_seed_file": "evals/hermes-lesson-polish/../../etc/passwd",
                    },
                }, "runner-hc2")
                self.assertEqual(u2, "")
                self.assertEqual(tid2, "")
                self.assertIn("hermes_seed_file", err2)
                self.assertEqual(len(captured), 2)
            finally:
                (
                    self.ra.HERMES_LANES,
                    self.ra.hermes_available,
                    self.ra.dr_module,
                    self.ra.rt_launch,
                ) = saved
                Path.home = orig_home

    def test_start_hermes_lane_bounded_forwards_prompt_expect_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "home"
            fake_home.mkdir()
            fake_root = Path(td) / "repo"
            runner = fake_root / "scripts" / "hermes" / "hermes_lesson_polish_runner.py"
            runner.parent.mkdir(parents=True)
            runner.write_text("# stub\n")
            captured = []

            class FakeDr:
                @staticmethod
                def repos():
                    return {"chaba": {"path": str(fake_root)}}

            saved = (
                self.ra.HERMES_LANES,
                self.ra.hermes_available,
                self.ra.dr_module,
                self.ra.rt_launch,
            )
            orig_home = Path.home
            try:
                self.ra.HERMES_LANES = True
                self.ra.hermes_available = lambda: True
                self.ra.dr_module = lambda: FakeDr
                self.ra.rt_launch = lambda u, desc, shell, timeout_s=900, env=None: (
                    captured.append(shell) or "")
                Path.home = staticmethod(lambda: fake_home)

                u, tid, err = self.ra.start_hermes_lane({
                    "id": "hermes-bounded-1",
                    "title": "Summarize the fleet",
                    "action": {
                        "type": "dispatch", "repo": "chaba",
                        "executor": "hermes", "task_class": "summary",
                        "prompt": "Summarize idc02 health in one line.",
                        "expect": {"facts": ["idc02"]},
                    },
                }, "runner-hb1")
                self.assertEqual(err, "")
                self.assertEqual(u, "devin-task-hb1")
                self.assertIn("--task-class summary", captured[0])
                self.assertIn("--prompt-file", captured[0])
                self.assertIn("--expect-file", captured[0])
                self.assertIn("--artifact evals/hermes-lane/out/hermes-bounded-1.json",
                              captured[0])
                self.assertNotIn("--seed-file", captured[0])

                # artifact outside roots fails closed
                u2, tid2, err2 = self.ra.start_hermes_lane({
                    "id": "hermes-bounded-bad",
                    "action": {
                        "type": "dispatch", "repo": "chaba",
                        "executor": "hermes", "task_class": "summary",
                        "prompt": "x", "artifact": "scripts/evil.py",
                    },
                }, "runner-hb2")
                self.assertEqual(u2, "")
                self.assertIn("outside the hermes bounded roots", err2)

                # unadmitted class fails closed
                u3, tid3, err3 = self.ra.start_hermes_lane({
                    "id": "hermes-bad-class",
                    "action": {
                        "type": "dispatch", "repo": "chaba",
                        "executor": "hermes", "task_class": "repo_fix",
                    },
                }, "runner-hb3")
                self.assertEqual(u3, "")
                self.assertIn("task_class", err3)
            finally:
                (
                    self.ra.HERMES_LANES,
                    self.ra.hermes_available,
                    self.ra.dr_module,
                    self.ra.rt_launch,
                ) = saved
                Path.home = orig_home


class HermesBoardApiAndRunnerSafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("board_api", REPO / "scripts" / "board" / "board-api.py")

    def test_do_create_hermes_validation(self):
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            saved_dir = self.api.CARD_DIR
            saved_render = getattr(self.api, "render", None)
            try:
                self.api.CARD_DIR = cdir
                if saved_render is not None:
                    self.api.render = lambda *a, **kw: None
                with mock.patch.object(self.api, "_coverage_overlap_notes", return_value=[]):
                    res = self.api.do_create({
                        "id": "hermes-canary-ok",
                        "title": "Hermes canary test",
                        "column": "backlog",
                        "action": {
                            "type": "dispatch",
                            "repo": "chaba",
                            "executor": "hermes",
                            "task_class": "lesson_polish",
                            "target_host": "idc02",
                            "hermes_seed_file": "evals/hermes-lesson-polish/seed-2026-12-29.json",
                            "hermes_max_lessons": 1,
                        },
                    }, "tony")
                self.assertEqual(res["id"], "hermes-canary-ok")
                self.assertTrue((cdir / "hermes-canary-ok.yml").is_file())

                # bounded classes admitted (hermes-lane-expansion card)
                res2 = self.api.do_create({
                    "id": "hermes-bounded-ok",
                    "title": "Hermes bounded extract",
                    "column": "backlog",
                    "action": {
                        "type": "dispatch", "repo": "chaba",
                        "executor": "hermes", "task_class": "structured_extract",
                        "target_host": "idc02",
                        "prompt": "Extract the hosts from this text.",
                        "expect": {"required_keys": ["hosts"]},
                    },
                }, "tony")
                self.assertEqual(res2["id"], "hermes-bounded-ok")

                bad_cases = [
                    {"task_class": "bogus_class"},
                    {"task_class": "lesson_polish", "hermes_seed_file": "evals/hermes-lesson-polish/../secret.json"},
                    {"task_class": "lesson_polish", "hermes_seed_file": "/etc/passwd"},
                    {"task_class": "lesson_polish", "hermes_seed_file": "evals/other/seed.json"},
                    {"task_class": "lesson_polish", "hermes_max_lessons": 0},
                    {"task_class": "lesson_polish", "hermes_max_lessons": 21},
                    {"task_class": "lesson_polish", "hermes_max_lessons": True},
                ]
                for idx, patch_act in enumerate(bad_cases):
                    act = {"type": "dispatch", "repo": "chaba", "executor": "hermes"}
                    act.update(patch_act)
                    with self.subTest(patch_act=patch_act):
                        with self.assertRaises(ValueError):
                            self.api.do_create({
                                "id": f"hermes-bad-{idx}",
                                "title": "Bad hermes card",
                                "column": "backlog",
                                "action": act,
                            }, "tony")
            finally:
                self.api.CARD_DIR = saved_dir
                if saved_render is not None:
                    self.api.render = saved_render

    def test_runner_refuses_seed_file_with_live_upsert(self):
        with tempfile.TemporaryDirectory() as td:
            runner = REPO / "scripts" / "hermes" / "hermes_lesson_polish_runner.py"
            p = subprocess.run(
                [
                    sys.executable, str(runner),
                    "--out-dir", td,
                    "--seed-file", "evals/hermes-lesson-polish/seed-2026-12-29.json",
                    "--live-upsert",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(p.returncode, 2)
            self.assertIn("shadow-only", p.stderr)

    def test_live_upsert_uses_wikitext_no_th_contract(self):
        runner = _load(
            "hermes_lesson_polish_runner",
            REPO / "scripts" / "hermes" / "hermes_lesson_polish_runner.py",
        )
        seen = {}

        class FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake_urlopen(req, timeout=45):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return FakeResp()

        with mock.patch.object(runner.urllib.request, "urlopen", fake_urlopen):
            ok, note = runner._live_upsert("https://board.example", {
                "slug": "lesson-abc",
                "topic": "Sample Topic",
                "level": "working",
                "source": "chat",
                "next_review": "2027-01-21",
                "content": "Body text\n\n=== ไทย ===\nสรุป",
            })
        self.assertTrue(ok)
        self.assertEqual(note, "HTTP 200")
        self.assertEqual(seen["url"], "https://board.example/lesson")
        body = seen["body"]
        self.assertNotIn("op", body)
        self.assertEqual(body["from"], "chaba")
        self.assertEqual(body["format"], "wikitext")
        self.assertTrue(body["no_th"])
        self.assertEqual(body["topic"], "Sample Topic")
        self.assertEqual(body["level"], "working")
        self.assertEqual(body["source"], "chat")
        self.assertEqual(body["next_review"], "2027-01-21")
        self.assertEqual(body["content"], "Body text\n\n=== ไทย ===\nสรุป")

    def test_lessons_audit_queues_hermes_on_idc02(self):
        la = _load("lessons_audit", REPO / "scripts" / "lessons-audit.py")
        out = la.queue_polish(
            [{"slug": "lesson-x", "topic": "demo", "flags": ["R1:overdue"]}],
            "new-flags",
            "docs/reports/lesson-audit/latest.json",
            dry_run=True,
        )
        self.assertEqual(out["card_body"]["action"], {
            "type": "dispatch",
            "repo": "chaba",
            "executor": "hermes",
            "task_class": "lesson_polish",
            "target_host": "idc02",
        })

    def test_runner_default_max_lessons_is_30(self):
        runner_src = (
            REPO / "scripts" / "hermes" / "hermes_lesson_polish_runner.py"
        ).read_text(encoding="utf-8")
        self.assertIn('ap.add_argument("--max-lessons", type=int, default=30)', runner_src)


if __name__ == "__main__":
    unittest.main()
