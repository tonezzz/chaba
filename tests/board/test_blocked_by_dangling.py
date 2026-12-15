"""KNB-2104 regression: a blocked_by that resolves to no card must not
starve the dependent silently.

Observed live 2026-12-08: tei-cuda-leg-vram-budget +
llm-speculative-decode-bench sat queued ~30h — blocked_by pointed at
tei-hf-serving-eval, which close-out GC removed from the board
entirely. claim_pass resolved by_id.get() to {} and
blocker_released({}) returned False, so the card was skipped every
pass with zero comms. kanban-dispatch's gate already treats a missing
blocker file as released; runner-agent now matches, and claim_pass
posts a rate-limited note so the release is auditable.
"""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/runner-agent.py"


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _queued(cid: str, **kw) -> dict:
    c = {"id": cid, "column": "backlog", "title": cid,
         "action": {"type": "dispatch", "status": "queued"}}
    c.update(kw)
    return c


class BlockerReleasedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_missing_blocker_releases(self):
        self.assertTrue(self.mod.blocker_released({}))
        self.assertTrue(self.mod.blocker_released(None or {}))

    def test_done_column_releases(self):
        self.assertTrue(self.mod.blocker_released(
            {"id": "b", "column": "done"}))

    def test_finished_action_releases(self):
        self.assertTrue(self.mod.blocker_released(
            {"id": "b", "column": "doing",
             "action": {"status": "done", "verified": True}}))

    def test_failed_verification_holds(self):
        self.assertFalse(self.mod.blocker_released(
            {"id": "b", "column": "doing",
             "action": {"status": "done", "verified": False}}))

    def test_unfinished_blocker_holds(self):
        self.assertFalse(self.mod.blocker_released(
            {"id": "b", "column": "doing",
             "action": {"status": "running"}}))
        self.assertFalse(self.mod.blocker_released({"id": "b"}))


class DanglingBlockedByClaimTest(unittest.TestCase):
    """claim_pass end-to-end: missing blocker -> claim + auditable note;
    real blocker semantics unchanged."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in (
            "api", "claimable", "_claim_order", "_capacity_reason",
            "claim_executor", "retry_gate", "gpu_preflight",
            "note_defer", "start_task", "CAP",
            "FLEET_BRAKE_ENABLED", "DEVIN_LANE_ON")}
        m.FLEET_BRAKE_ENABLED = False   # fleet advisory state stays out
        m.DEVIN_LANE_ON = False
        self._env = os.environ.get("JEV_LANE")
        os.environ["JEV_LANE"] = "0"
        self.cards = []
        self.claimed = []
        self.defers = []

        def fake_api(path, body=None):
            if path == "/cards":
                return {"cards": self.cards}
            if path == "/action":
                self.claimed.append((path, dict(body or {})))
            return {}

        m.api = fake_api
        m.claimable = lambda c: (
            "dispatch" if _act_status(c) == "queued" else "")
        m._claim_order = lambda cards: cards
        m._capacity_reason = lambda st: ""
        m.claim_executor = lambda c: ""
        m.retry_gate = lambda c: ""
        m.gpu_preflight = lambda c: ""
        m.note_defer = lambda card, kind, reason, **kw: self.defers.append(
            (card.get("id"), kind, reason, kw))
        m.start_task = lambda c, t: (f"unit-{c['id']}", "tid", "")
        m.CAP = 10

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.mod, k, v)
        if self._env is None:
            os.environ.pop("JEV_LANE", None)
        else:
            os.environ["JEV_LANE"] = self._env

    def _claims(self):
        return [b.get("id") for p, b in self.claimed
                if p == "/action" and b.get("do") == "claim"]

    def test_dangling_blocker_claims_and_notes(self):
        self.cards = [_queued("dep", blocked_by="ghost-blocker")]
        self.assertTrue(self.mod.claim_pass({}))
        self.assertEqual(self._claims(), ["dep"])
        self.assertEqual(len(self.defers), 1)
        cid, kind, reason, kw = self.defers[0]
        self.assertEqual((cid, kind), ("dep", "blocked-by"))
        self.assertEqual(kw.get("verb"), "notes")
        self.assertIn("ghost-blocker", reason)

    def test_unreleased_blocker_still_holds_silently(self):
        blocker = _queued("blocker")
        blocker["action"]["status"] = "running"
        self.cards = [blocker, _queued("dep", blocked_by="blocker")]
        self.mod.claim_pass({})
        self.assertEqual(self._claims(), [])
        self.assertEqual(self.defers, [])

    def test_released_blocker_claims_without_note(self):
        blocker = {"id": "blocker", "column": "done",
                   "action": {"status": "done", "verified": True}}
        self.cards = [blocker, _queued("dep", blocked_by="blocker")]
        self.mod.claim_pass({})
        self.assertEqual(self._claims(), ["dep"])
        self.assertEqual(self.defers, [])

    def test_nonstring_blocked_by_does_not_crash(self):
        # malformed YAML (list/scalar drift) must not TypeError the pass
        self.cards = [_queued("dep", blocked_by=["a", "b"])]
        self.mod.claim_pass({})
        self.assertEqual(self._claims(), ["dep"])
        self.assertEqual(len(self.defers), 1)


def _act_status(card: dict) -> str:
    a = card.get("action")
    return str(a.get("status") or "") if isinstance(a, dict) else ""


if __name__ == "__main__":
    unittest.main()
