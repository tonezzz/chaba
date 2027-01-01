"""OPS-3855 regression: the S5 branch-code admission window
and the pending_independent closeout tri-state.

branch-code served supervised-only until the 2027-01-01 unattended
flip (Tony directive after the OPS-3865 pilot passed). Hosts at S5 now
admit a branch_code envelope in EITHER supervision mode when it is
strong-tier-modelled, rollback-carrying and independent_devin-verified;
hosts below S5 keep the S3/S4 window verbatim. A clean run ends
verification_status=pending_independent BY DESIGN — the closeout must
hold the merge WITHOUT a failure verdict (tri-state None), write a
durable closeout_independent_review_pending packet, and never write
profile-verified.json (which merge-sweep reads as mergeable proof).
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/runner-agent.py"
sys.path.insert(0, str(REPO / "scripts" / "board"))
sys.path.insert(0, str(REPO / "scripts" / "devnest"))

ENVELOPE = {
    "id": "opencode-lane-s5-branch-pilot-1",
    "card": "opencode-lane-s5-branch-pilot-1",
    "task_class": "branch_code",
    "stage": "S5",
    "target_host": "con01",
    "executor": "opencode",
    "profile": "branch-code",
    "model": "litellm/or-deepseek-v4-flash",
    "provider": "litellm",
    "unattended": False,
    "mcp_allowlist": [],
    "allowed_paths": ["scripts/board/"],
    "artifact": {
        "path": "evals/opencode-lane/out/s5-branch-pilot-1.json",
        "schema": "evals/opencode-lane/profiles/branch-code/fixture/task.yaml #contract.required_fields",
    },
    "verifier": {
        "type": "independent_devin",
        "ref": "evals/opencode-lane/profiles/branch-code/fixture/verify.py",
        "require_tests": True,
        "require_review": True,
    },
    "escalation": {"on_fail": "manual",
                   "allowed_on_fail": ["manual", "hold"], "max_retries": 0},
    "rollback": {"kind": "worktree-drop"},
    "heartbeat": {"required": True, "stale_s": 300},
    "timeout_s": 420,
}


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card() -> dict:
    env = copy.deepcopy(ENVELOPE)
    return {
        "id": env["card"], "column": "backlog", "title": env["card"],
        "spec": "implement the bounded pilot change",
        "action": {
            "type": "dispatch", "status": "queued", "repo": "chaba",
            "executor": "opencode",
            "agent_profile": "branch-code", "profile": "branch-code",
            "model": "litellm/or-deepseek-v4-flash",
            "target_host": "con01",
            "artifact": "evals/opencode-lane/out/s5-branch-pilot-1.json",
            "task_class": "branch_code",
            # the deepseek strong tier is spend-bearing — the OPS-2555
            # gate requires explicit budget approval (Tony picked this
            # model in the answered phase-4 request, so the pilot card
            # carries the flag)
            "paid_approved": True,
            "lane_envelope": env,
        },
    }


class S5BranchCodeAdmissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.orig_host_key = cls.mod._host_key
        cls.mod._host_key = lambda: "con01"
        cls.mod.HOST = "con01"
        import opencode_profiles as ocp
        cls.ocp = ocp
        cls.orig_load_stage = ocp.lane_gate.load_stage

    @classmethod
    def tearDownClass(cls):
        cls.mod._host_key = cls.orig_host_key
        cls.ocp.lane_gate.load_stage = cls.orig_load_stage

    def _prepare(self, card=None):
        prof = self.ocp.load_profile("branch-code")
        return self.mod.prepare_profile_dispatch(
            card or _card(), "probe", prof,
            "litellm/or-deepseek-v4-flash", self.ocp)

    def _at_stage(self, stage, fn):
        self.ocp.lane_gate.load_stage = lambda: {"current_stage": stage}
        try:
            return fn()
        finally:
            self.ocp.lane_gate.load_stage = self.orig_load_stage

    def test_envelope_passes_lane_lint_and_profile_consistency(self):
        import lane_gate
        errs = lane_gate.lint_envelope(copy.deepcopy(ENVELOPE))
        self.assertEqual([], errs)
        prof = self.ocp.load_profile("branch-code")
        self.assertEqual([], self.ocp.check_envelope(
            copy.deepcopy(ENVELOPE), prof))

    def test_s5_host_admits_supervised_branch_code(self):
        env = self._at_stage("S5", self._prepare)
        self.assertEqual(False, env["unattended"])  # never flipped true
        self.assertEqual("probe", env["id"])

    def test_s4_host_refuses_branch_code(self):
        def go():
            with self.assertRaises((ValueError, TypeError, KeyError)):
                self._prepare()
        self._at_stage("S4", go)

    def test_unattended_true_admitted_at_s5_since_flip(self):
        # 2027-01-01 unattended flip: unattended branch-code envelopes
        # queue + run now — the merge is still held for independent
        # attestation either way (that floor never moved).
        card = _card()
        card["action"]["lane_envelope"]["unattended"] = True
        env = self._at_stage("S5", lambda: self._prepare(card))
        self.assertEqual(True, env["unattended"])  # preserved, not flipped
        self.assertEqual("probe", env["id"])

    def test_non_strong_model_refused(self):
        card = _card()
        card["action"]["lane_envelope"]["model"] = \
            "litellm/gemini-3.5-flash-lite"
        card["action"]["model"] = "litellm/gemini-3.5-flash-lite"

        def go():
            with self.assertRaises((ValueError, TypeError, KeyError)):
                prof = self.ocp.load_profile("branch-code")
                self.mod.prepare_profile_dispatch(
                    card, "probe", prof, "litellm/gemini-3.5-flash-lite",
                    self.ocp)
        self._at_stage("S5", go)

    def test_missing_rollback_refused(self):
        card = _card()
        card["action"]["lane_envelope"]["rollback"] = {"kind": "none"}

        def go():
            with self.assertRaises((ValueError, TypeError, KeyError)):
                self._prepare(card)
        self._at_stage("S5", go)

    def test_contract_probe_defers_branch_code_below_s5(self):
        def go():
            reason = self.mod._lane_contract_defer(_card())
            self.assertTrue(reason, "S4 host must defer branch_code")
            self.assertIn("no attempt burned", reason)
        self._at_stage("S4", go)

    def test_contract_probe_passes_at_s5(self):
        self.assertEqual(
            "", self._at_stage(
                "S5", lambda: self.mod._lane_contract_defer(_card())))


class S5PendingIndependentCloseoutTest(unittest.TestCase):
    """finish_profile_dispatch tri-state: None = hold merge, no failure."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.orig_host_key = cls.mod._host_key
        cls.mod._host_key = lambda: "con01"
        cls.mod.HOST = "con01"
        import opencode_profiles as ocp
        cls.ocp = ocp
        cls.orig_load_stage = ocp.lane_gate.load_stage
        ocp.lane_gate.load_stage = lambda: {"current_stage": "S5"}

    @classmethod
    def tearDownClass(cls):
        cls.mod._host_key = cls.orig_host_key
        cls.ocp.lane_gate.load_stage = cls.orig_load_stage

    def setUp(self):
        self.prof = self.ocp.load_profile("branch-code")
        self.card = _card()

    def _prepare(self):
        return self.mod.prepare_profile_dispatch(
            self.card, "actual-task", self.prof,
            "litellm/or-deepseek-v4-flash", self.ocp)

    def closeout_fixture(self, denials=0):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.taskdir = Path(self.tmp.name) / "task"
        self.taskdir.mkdir()
        self.wt = Path(self.tmp.name) / "worktree"
        self.rd = self.wt / "evals/opencode-lane/runs/actual-task-run"
        self.rd.mkdir(parents=True)
        self.frozen = self._prepare()
        artifact = b'{"task":"pilot","artifact_complete":true}\n'
        (self.rd / "artifact.out").write_bytes(artifact)
        dest = self.wt / self.frozen["artifact"]["path"]
        dest.parent.mkdir(parents=True)
        dest.write_bytes(artifact)
        (self.rd / "events.jsonl").write_text(
            json.dumps({"part": {"tool": "bash", "state": {
                "status": "completed",
                "input": {"command": "python3 -m unittest tests.x"},
                "metadata": {"exit": 0},
                "output": "OK"}}}) + "\n")
        (self.rd / "prompt.md").write_text(
            self.ocp.build_prompt(self.frozen, self.prof))
        config = self.ocp.render_config(self.frozen, self.prof)
        config.pop("_allowfile", None)
        (self.rd / "opencode.json").write_text(json.dumps(config))
        (self.rd / "manifest.json").write_text(json.dumps({
            "envelope": self.frozen,
            "profile": {k: v for k, v in self.prof.items()
                        if k != "_path"}}))
        self.metric = self.ocp.lane_gate.new_metric(self.frozen,
                                                    "opencode")
        self.metric.update(
            verifier_pass=False, artifact_landed=True,
            failure_reason="pending_review",
            verification_status="pending_independent",
            pending_review_id="rev-" + "ab" * 8,
            tool_denials=denials, escalated=False)
        self.records = [self.metric]
        self.run = {"job": "actual-task",
                    "verification_status": "pending_independent",
                    "exit_code": 0,
                    "admit": {"admit": True, "stage": "S5"},
                    "metric": self.metric, "scope_violations": []}
        (self.rd / "run.json").write_text(json.dumps(self.run))
        (self.rd / "pending-review.json").write_text(json.dumps({
            "schema": "pending_independent_review/1",
            "review_id": self.metric["pending_review_id"],
            "env": self.frozen, "metric": self.metric,
            "producer_session": "producer-ses-1",
            "evidence_sha256": {"events.jsonl": "ab" * 32}}))
        (self.taskdir / "profile-result.json").write_text(
            json.dumps({"run_dir": str(self.rd)}))
        (self.taskdir / "exit_code").write_text("0")
        self.meta = {
            "card": self.card["id"], "worktree": str(self.wt),
            "lane_envelope": self.frozen,
            "verifier_sha256": hashlib.sha256(
                (REPO / self.frozen["verifier"]["ref"])
                .read_bytes()).hexdigest()}
        self.fake = types.SimpleNamespace(
            REPO=REPO, load_profile=self.ocp.load_profile,
            check_envelope=self.ocp.check_envelope,
            render_config=self.ocp.render_config,
            build_prompt=self.ocp.build_prompt,
            artifact_matches_snapshot=self.ocp.artifact_matches_snapshot,
            lane_gate=types.SimpleNamespace(
                lint_envelope=self.ocp.lane_gate.lint_envelope,
                STAGE_ORDER=self.ocp.lane_gate.STAGE_ORDER,
                load_stage=lambda: {"current_stage": "S5"},
                qualification_ledger=lambda st: self.records),
            audit_events=lambda *a, **k: {},
            _verify=lambda *a: {"verdict": "skipped"})

    def finish(self):
        return self.mod.finish_profile_dispatch(
            self.card["id"], self.taskdir, self.meta, self.card,
            self.fake)

    def test_pending_independent_holds_merge_without_failure(self):
        self.closeout_fixture()
        verdict, notes = self.finish()
        self.assertIsNone(verdict, notes)
        self.assertTrue(any("independent_devin" in n for n in notes))
        self.assertTrue(any("NOT" in n and "merged" in n for n in notes))
        # durable closeout packet, never a mergeable proof
        packet = json.loads(
            (self.taskdir / "profile-independent-review.json")
            .read_text())
        self.assertEqual("closeout_independent_review_pending/1",
                         packet["schema"])
        self.assertEqual(self.metric["pending_review_id"],
                         packet["review_id"])
        self.assertFalse((self.taskdir / "profile-verified.json")
                         .exists())
        usage = json.loads((self.taskdir / "usage.json").read_text())
        self.assertEqual("pending_independent", usage["verdict"])
        self.assertNotIn("verifier_pass", usage)

    def test_pending_independent_with_denials_is_a_real_failure(self):
        self.closeout_fixture(denials=1)
        verdict, notes = self.finish()
        self.assertFalse(verdict)
        self.assertFalse((self.taskdir /
                          "profile-independent-review.json").exists())

    def test_missing_pending_review_packet_holds_as_failure(self):
        self.closeout_fixture()
        (self.rd / "pending-review.json").unlink()
        verdict, notes = self.finish()
        self.assertFalse(verdict)


def _load_named(name):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BoardApiBranchCodeDoorTest(unittest.TestCase):
    """board-api do_create admits branch_code only as a fully matching
    supervised S5 envelope — anything weaker fails closed at the door
    instead of queueing into a silent starvation shape."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load_named("dispatch_repos.py")
        cls.api = _load_named("board-api.py")
        cls.api.dr = cls.dr

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.now = lambda: "2026-12-31T00:00:00Z"
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.save = lambda pth, c: None

    def _body(self, **env_over):
        env = copy.deepcopy(ENVELOPE)
        env.update(env_over)
        return {"id": env["card"], "title": env["card"],
                "spec": "bounded pilot",
                "action": {
                    "type": "dispatch", "repo": "chaba",
                    "executor": "opencode", "profile": "branch-code",
                    "agent_profile": "branch-code",
                    "model": env["model"],
                    "target_host": "con01",
                    "artifact": env["artifact"]["path"],
                    "task_class": "branch_code",
                    "lane_envelope": env,
                }}

    def test_valid_supervised_s5_envelope_admitted(self):
        out = self.api.do_create(self._body(), "test")
        self.assertEqual(out.get("id"), ENVELOPE["card"], out)

    def test_unattended_true_admitted_since_flip(self):
        out = self.api.do_create(self._body(unattended=True), "test")
        self.assertEqual(out.get("id"), ENVELOPE["card"], out)

    def test_wrong_stage_refused(self):
        with self.assertRaises(ValueError):
            self.api.do_create(self._body(stage="S4"), "test")

    def test_missing_rollback_refused(self):
        with self.assertRaises(ValueError):
            self.api.do_create(self._body(rollback={"kind": "none"}),
                               "test")

    def test_weak_verifier_refused(self):
        with self.assertRaises(ValueError):
            self.api.do_create(
                self._body(verifier={"type": "held_out_py",
                                     "ref": "x.py"}), "test")


if __name__ == "__main__":
    unittest.main()
