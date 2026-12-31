"""KNB-3781 regression: a staged lane_envelope that fails the start-time
admission contract deterministically must DEFER at claim with zero
attempt cost — never claim-and-burn.

Live incident: opencode-doc-draft-pool-proof-20261228 was queue-staged
with model litellm/agent-local on 2026-12-28, the same day the
doc-draft profile deliberately banned that model (scratch-cwd tool
denials — card doc-draft-agent-local-tool-denial-fails-a90740). Every
pool host then claimed the card and failed start with the identical
host-invariant contract error (profile_denied_model / lane envelope
differs), burning the whole attempt budget (2/2) into a human-review
cap without one real run. Retrying can never heal a contract mismatch
— only re-staging can — so the claim probe
(_lane_contract_defer) now dry-runs prepare_profile_dispatch (pure
validation; all writes happen later in launch_profile_dispatch) and
defers with a board-visible note instead.
"""

from __future__ import annotations

import copy
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/runner-agent.py"

# verbatim envelope shape of opencode-doc-draft-pool-proof-20261228 as
# staged 2026-12-28 (stale model pin — the incident input)
STALE_ENVELOPE = {
    "id": "opencode-doc-draft-pool-proof-20261228",
    "card": "opencode-doc-draft-pool-proof-20261228",
    "task_class": "report",
    "stage": "S1",
    "target_host": "idc02",
    "executor": "opencode",
    "profile": "doc-draft",
    "model": "litellm/agent-local",
    "provider": "litellm",
    "unattended": True,
    "mcp_allowlist": [],
    "allowed_paths": ["evals/opencode-lane/out/"],
    "artifact": {
        "path": "evals/opencode-lane/out/opencode-doc-draft-pool-proof-20261228.md",
        "schema": "evals/opencode-lane/profiles/doc-draft/fixture/task.yaml #contract.required_fields",
    },
    "verifier": {
        "type": "held_out_py",
        "ref": "evals/opencode-lane/profiles/doc-draft/fixture/verify.py",
    },
    "escalation": {"on_fail": "manual",
                   "allowed_on_fail": ["manual"], "max_retries": 1},
    "rollback": {"kind": "none"},
    "heartbeat": {"required": True, "stale_s": 300},
    "timeout_s": 420,
}

ART = "evals/opencode-lane/out/opencode-doc-draft-pool-proof-20261228.md"


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(env: dict, model: str) -> dict:
    return {
        "id": env["card"],
        "column": "backlog",
        "title": env["card"],
        "spec": "prove the doc-draft pool path",
        "action": {
            "type": "dispatch", "status": "queued", "repo": "chaba",
            "lane": "free_lane", "executor": "opencode",
            "agent_profile": "doc-draft", "profile": "doc-draft",
            "model": model, "host": "idc02", "target_host": "idc02",
            "artifact": ART, "task_class": "report",
            "lane_envelope": copy.deepcopy(env),
        },
    }


class LaneContractDeferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        # the probe is per-host — simulate a pool member so the pool
        # gate itself passes and only the contract decides
        cls.orig_host_key = cls.mod._host_key
        cls.mod._host_key = classmethod(lambda *a: "idc02") \
            if isinstance(cls.orig_host_key, classmethod) else (lambda: "idc02")

    @classmethod
    def tearDownClass(cls):
        cls.mod._host_key = cls.orig_host_key

    def test_stale_denied_model_defers(self):
        """the incident shape: envelope+action pin litellm/agent-local,
        which doc-draft now bans — deterministic contract failure."""
        c = _card(STALE_ENVELOPE, "litellm/agent-local")
        reason = self.mod._lane_contract_defer(c)
        self.assertTrue(reason, "stale denied-model envelope must defer")
        self.assertIn("admission contract", reason)
        self.assertIn("no attempt burned", reason)

    def test_resequenced_envelope_admits(self):
        """same card re-staged with the profile's current free_lane
        pick (default_for_lane gemini-3.5-flash-lite) passes the probe
        — proof the defer clears once the envelope is repaired."""
        env = copy.deepcopy(STALE_ENVELOPE)
        env["model"] = "litellm/gemini-3.5-flash-lite"
        c = _card(env, "litellm/gemini-3.5-flash-lite")
        self.assertEqual("", self.mod._lane_contract_defer(c))

    def test_unstaged_card_is_not_this_probes_problem(self):
        c = _card(STALE_ENVELOPE, "litellm/agent-local")
        c["action"].pop("lane_envelope")
        self.assertEqual("", self.mod._lane_contract_defer(c))

    def test_probe_has_no_side_effects(self):
        """the dry-run must not mutate the card's envelope — the run
        that eventually claims writes lane-envelope.json itself."""
        c = _card(STALE_ENVELOPE, "litellm/agent-local")
        before = copy.deepcopy(c["action"]["lane_envelope"])
        self.mod._lane_contract_defer(c)
        self.assertEqual(before, c["action"]["lane_envelope"])


if __name__ == "__main__":
    unittest.main()
