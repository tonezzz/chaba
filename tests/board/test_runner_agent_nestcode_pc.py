"""Unit tests for the NestCode Stage-1 `pc` advisory primer hook in runner-agent.py (OPS-3891 Phase 2)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"

import lesson_primer  # noqa: E402


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent_nestcode_pc", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _proc(rc=0, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


def _card(tags=None, **action_kw):
    a = {"type": "dispatch", "status": "queued", "repo": "chaba"}
    a.update(action_kw)
    return {
        "id": "pc-canary-card",
        "title": "pc canary test",
        "spec": "Update scripts/nestcode/stage1_pc.py",
        "tags": list(tags or []),
        "column": "backlog",
        "action": a,
    }


class _FakeStage1:
    DEFAULT_MODEL = "gemini-3.5-flash-lite-free"

    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    def generate_stage1_pc(self, spec, **kw):
        self.calls.append((spec, kw))
        if self.exc is not None:
            raise self.exc
        return self.result

    def format_primer_block(self, res):
        return (
            "## STAGE-1 DRAFT PSEUDOCODE (ADVISORY)\n\n"
            "> Advisory algorithm outline — codebase conventions and compiler/test errors always override this outline.\n\n"
            f"{res['pseudocode']}\n"
        )

    def format_comms_line(self, res):
        return f"nestcode-pc injected (model={res['model']}, 1.5s, 400 tok)"


class NestCodePcHookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in ("OPENCODE_LANES", "DISPATCH", "HOST")}
        self._saved_fn = {
            k: getattr(m, k)
            for k in (
                "sh",
                "classify_lane",
                "dr_module",
                "enforce_task_limits",
                "task_runtime",
                "devin_lane_acquire",
                "devin_lane_release",
                "stage1_pc_module",
            )
        }
        m.DISPATCH = str(SCRIPT)
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        m.task_runtime = lambda: "systemd"
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append(argv) or _proc(0, "fake-pc-tid-99\n")
        m.devin_lane_acquire = lambda cid: (True, "ok")
        m.devin_lane_release = lambda *a, **k: None

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)
        m.LAST_PC_COMMS.clear()
        m.LAST_PC_RESULT = None

    def _task_arg(self) -> str:
        self.assertEqual(len(self.calls), 1)
        return self.calls[0][3]

    def test_env_off_skips_stage1(self):
        fake = _FakeStage1(result={"ok": True, "pseudocode": "- step", "model": "m"})
        self.mod.stage1_pc_module = lambda: fake
        with mock.patch.dict(os.environ, {"NESTCODE_PC_PRIMER": "0"}), \
             mock.patch.object(lesson_primer, "build", return_value=[]), \
             mock.patch.object(lesson_primer, "build_good", return_value=[]):
            unit, tid, err = self.mod.start_task(_card(tags=["nestcode-pc"], executor="devin"), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(fake.calls, [])
        self.assertNotIn("STAGE-1 DRAFT PSEUDOCODE", self._task_arg())

    def test_missing_tag_skips_stage1(self):
        fake = _FakeStage1(result={"ok": True, "pseudocode": "- step", "model": "m"})
        self.mod.stage1_pc_module = lambda: fake
        with mock.patch.dict(os.environ, {"NESTCODE_PC_PRIMER": "1"}), \
             mock.patch.object(lesson_primer, "build", return_value=[]), \
             mock.patch.object(lesson_primer, "build_good", return_value=[]):
            unit, tid, err = self.mod.start_task(_card(tags=["nestcode"], executor="devin"), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(fake.calls, [])
        self.assertNotIn("STAGE-1 DRAFT PSEUDOCODE", self._task_arg())

    def test_env_and_tag_inject_primer_and_persist_artifact(self):
        res = {"ok": True, "pseudocode": "- step 1\n- step 2", "model": "gemini-3.5-flash-lite-free"}
        fake = _FakeStage1(result=res)
        self.mod.stage1_pc_module = lambda: fake
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            td = fake_home / ".local/share/devin-dispatch/tasks/fake-pc-tid-99"
            td.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"NESTCODE_PC_PRIMER": "1"}), \
                 mock.patch.object(Path, "home", return_value=fake_home), \
                 mock.patch.object(lesson_primer, "build", return_value=[]), \
                 mock.patch.object(lesson_primer, "build_good", return_value=[]):
                unit, tid, err = self.mod.start_task(_card(tags=["nestcode-pc"], executor="devin"), "dispatch")
            self.assertEqual(err, "")
            self.assertEqual(tid, "fake-pc-tid-99")
            self.assertEqual(len(fake.calls), 1)
            task = self._task_arg()
            self.assertIn("## STAGE-1 DRAFT PSEUDOCODE (ADVISORY)", task)
            self.assertIn("override this outline", task)
            self.assertIn("- step 1", task)
            self.assertEqual(
                self.mod.LAST_PC_COMMS,
                ["nestcode-pc injected (model=gemini-3.5-flash-lite-free, 1.5s, 400 tok)"],
            )
            saved = json.loads((td / "stage1-pc.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["pseudocode"], "- step 1\n- step 2")

    def test_fail_open_on_missing_none_or_exception(self):
        cases = [
            lambda: None,
            lambda: _FakeStage1(result=None),
            lambda: _FakeStage1(exc=RuntimeError("boom")),
        ]
        for loader in cases:
            self.calls.clear()
            self.mod.stage1_pc_module = loader
            with mock.patch.dict(os.environ, {"NESTCODE_PC_PRIMER": "1"}), \
                 mock.patch.object(lesson_primer, "build", return_value=[]), \
                 mock.patch.object(lesson_primer, "build_good", return_value=[]):
                unit, tid, err = self.mod.start_task(_card(tags=["nestcode-pc"], executor="devin"), "dispatch")
            self.assertEqual(err, "")
            self.assertNotIn("STAGE-1 DRAFT PSEUDOCODE", self._task_arg())
            self.assertEqual(self.mod.LAST_PC_COMMS, [])


class NestCodePcCommsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        m = self.mod
        self._saved_env = os.environ.get("JEV_LANE")
        os.environ["JEV_LANE"] = "0"
        self._saved = {k: getattr(m, k) for k in ("DISPATCH", "FLEET_BRAKE_ENABLED", "DEVIN_LANE_ON")}
        self._saved_fn = {
            k: getattr(m, k)
            for k in (
                "api",
                "start_task",
                "push_capable",
                "gpu_preflight",
                "classify_lane",
                "dr_module",
                "overloaded",
                "note_defer",
                "task_runtime",
                "RETRY_FILE",
            )
        }
        m.DISPATCH = str(SCRIPT)
        m.task_runtime = lambda: "systemd"
        m.FLEET_BRAKE_ENABLED = False
        m.DEVIN_LANE_ON = False
        self._tmpdir = tempfile.TemporaryDirectory()
        m.RETRY_FILE = Path(self._tmpdir.name) / "retry-ledger.json"
        m.dr_module = lambda: None
        m.push_capable = lambda repo: True
        m.gpu_preflight = lambda card: ""
        m.overloaded = lambda: False
        m.note_defer = lambda *a, **k: None
        m.classify_lane = lambda card: "devin"
        self.posts = []

        def fake_api(path, body=None):
            if path == "/cards":
                return {"cards": self.cards}
            self.posts.append((path, dict(body or {})))
            return {}

        m.api = fake_api
        self.cards = []

    def tearDown(self):
        m = self.mod
        if self._saved_env is None:
            os.environ.pop("JEV_LANE", None)
        else:
            os.environ["JEV_LANE"] = self._saved_env
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)
        m.LAST_PC_COMMS.clear()
        m.LAST_PC_RESULT = None
        self._tmpdir.cleanup()

    def test_claim_pass_posts_and_clears_pc_comms(self):
        m = self.mod
        m.start_task = lambda card, typ: (
            m.LAST_PC_COMMS.append("nestcode-pc injected (model=m, 1.2s, 300 tok)"),
            ("devin-task-t", "t", ""),
        )[1]
        self.cards = [_card(tags=["nestcode-pc"], executor="devin")]
        self.assertTrue(m.claim_pass({}))
        texts = [b["text"] for p, b in self.posts if p == "/comment"]
        self.assertIn("nestcode-pc injected (model=m, 1.2s, 300 tok)", texts)
        self.assertEqual(m.LAST_PC_COMMS, [])


if __name__ == "__main__":
    unittest.main()
