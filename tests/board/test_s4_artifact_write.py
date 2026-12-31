"""KNB-3805 regression: the S4 reversible-write admission window.

Before this change the runner's staged-admission contract was compiled
for the S3 read-only window — artifact-write envelopes were refused at
start on EVERY host regardless of the lane's actual stage, so opening
S4 on con01 (operator fast-track 2026-12-31) could never have served a
write job. The window is now stage-aware: hosts whose lane state shows
S4/S5 admit the artifact-write profile + artifact_write class; hosts
below S4 keep the read-only window verbatim (their claim-probe defers
wrong_stage transiently, so pool cards wait for an S4 host instead of
failing).
"""

from __future__ import annotations

import copy
import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/runner-agent.py"
sys.path.insert(0, str(REPO / "scripts" / "board"))
sys.path.insert(0, str(REPO / "scripts" / "devnest"))

DRILL_ENVELOPE = {
    "id": "opencode-lane-s4-drill-write-verify-1",
    "card": "opencode-lane-s4-drill-write-verify-1",
    "task_class": "artifact_write",
    "stage": "S4",
    "target_host": "con01",
    "executor": "opencode",
    "profile": "artifact-write",
    "model": "litellm/gemini-3.5-flash-lite",
    "provider": "litellm",
    "unattended": True,
    "mcp_allowlist": [],
    "allowed_paths": ["evals/opencode-lane/out/"],
    "artifact": {
        "path": "evals/opencode-lane/out/s4-drill-write-verify-1.md",
        "schema": "evals/opencode-lane/profiles/artifact-write/fixture/task.yaml #contract.required_fields",
    },
    "verifier": {
        "type": "held_out_py",
        "ref": "evals/opencode-lane/profiles/artifact-write/fixture/verify.py",
    },
    "escalation": {"on_fail": "manual",
                   "allowed_on_fail": ["manual"], "max_retries": 1},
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
    env = copy.deepcopy(DRILL_ENVELOPE)
    return {
        "id": env["card"], "column": "backlog", "title": env["card"],
        "spec": "write the drill artifact",
        "action": {
            "type": "dispatch", "status": "queued", "repo": "chaba",
            "lane": "free_lane", "executor": "opencode",
            "agent_profile": "artifact-write", "profile": "artifact-write",
            "model": "litellm/gemini-3.5-flash-lite",
            "target_host": "con01",
            "artifact": "evals/opencode-lane/out/s4-drill-write-verify-1.md",
            "task_class": "artifact_write",
            "lane_envelope": env,
        },
    }


class S4ArtifactWriteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.orig_host_key = cls.mod._host_key
        cls.mod._host_key = lambda: "con01"
        import opencode_profiles as ocp
        cls.ocp = ocp
        cls.orig_load_stage = ocp.lane_gate.load_stage

    @classmethod
    def tearDownClass(cls):
        cls.mod._host_key = cls.orig_host_key
        cls.ocp.lane_gate.load_stage = cls.orig_load_stage

    def _prepare(self):
        prof = self.ocp.load_profile("artifact-write")
        return self.mod.prepare_profile_dispatch(
            _card(), "probe", prof, "litellm/gemini-3.5-flash-lite",
            self.ocp)

    def test_envelope_passes_lane_lint_and_profile_consistency(self):
        import lane_gate
        self.assertEqual([], lane_gate.lint_envelope(
            copy.deepcopy(DRILL_ENVELOPE)))
        prof = self.ocp.load_profile("artifact-write")
        self.assertEqual([], self.ocp.check_envelope(
            copy.deepcopy(DRILL_ENVELOPE), prof))

    def test_s4_host_admits_artifact_write(self):
        self.ocp.lane_gate.load_stage = lambda: {"current_stage": "S4"}
        try:
            self._prepare()   # must not raise
        finally:
            self.ocp.lane_gate.load_stage = self.orig_load_stage

    def test_s3_host_refuses_artifact_write(self):
        self.ocp.lane_gate.load_stage = lambda: {"current_stage": "S3"}
        try:
            with self.assertRaises((ValueError, TypeError, KeyError)):
                self._prepare()
        finally:
            self.ocp.lane_gate.load_stage = self.orig_load_stage

    def test_contract_probe_defers_write_on_s3_host(self):
        """the KNB-3781 claim probe must defer (zero attempt cost) on
        hosts whose lane can't serve the write — the card waits for
        the S4 host instead of burning attempts pool-wide."""
        self.ocp.lane_gate.load_stage = lambda: {"current_stage": "S3"}
        try:
            reason = self.mod._lane_contract_defer(_card())
            self.assertTrue(reason, "S3 host must defer artifact_write")
            self.assertIn("no attempt burned", reason)
        finally:
            self.ocp.lane_gate.load_stage = self.orig_load_stage

    def test_contract_probe_passes_on_s4_host(self):
        self.ocp.lane_gate.load_stage = lambda: {"current_stage": "S4"}
        try:
            self.assertEqual("", self.mod._lane_contract_defer(_card()))
        finally:
            self.ocp.lane_gate.load_stage = self.orig_load_stage


if __name__ == "__main__":
    unittest.main()
