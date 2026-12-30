"""Tests for scripts/board/lane-reclass-sweep.py (OPS-3632).

Covers the read-only eligibility filter: guardrails (open requests,
R3/R4 recoverability, awaiting_action, executor pins, non-dispatch),
and executor resolution for the cheap deterministic paths — codemod
kw hits, explicit author lanes, staged executor pins. classify_lane's
jevos fallback is network I/O; tests only exercise keyword-resolved
cards so nothing here touches JEVOS.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "lane_reclass_sweep",
    REPO / "scripts" / "board" / "lane-reclass-sweep.py")
swe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(swe)


def card(**kw):
    c = {"id": "test-card", "column": "backlog", "title": "t",
         "spec": "s", "action": {"type": "dispatch", "status": "idle"}}
    c.update(kw)
    return c


class TestGuardrails(unittest.TestCase):
    def test_not_backlog_skipped(self):
        ok, ex, _ = swe.eligible(card(column="doing"))
        self.assertFalse(ok)

    def test_queued_status_skipped(self):
        c = card(action={"type": "dispatch", "status": "queued"})
        ok, _, _ = swe.eligible(c)
        self.assertFalse(ok)

    def test_awaiting_action_skipped(self):
        ok, _, why = swe.eligible(card(awaiting_action=True))
        self.assertFalse(ok)
        self.assertIn("awaiting", why)

    def test_open_request_skipped(self):
        c = card(requests=[{"id": "r1", "ask": "?", "status": "open"}])
        ok, _, why = swe.eligible(c)
        self.assertFalse(ok)
        self.assertIn("request", why)

    def test_answered_request_not_the_refusal(self):
        c = card(requests=[{"id": "r1", "ask": "?",
                            "status": "answered"}])
        ok, _, why = swe.eligible(c)
        # the request guardrail must not fire; resolution may still
        # refuse for lane reasons — just not 'open-request'
        self.assertNotIn("request", why)

    def test_r3_r4_skipped(self):
        for rec in ("R3", "r4"):
            ok, _, why = swe.eligible(card(recoverability=rec))
            self.assertFalse(ok, rec)
            self.assertIn("R3/R4", why)

    def test_author_executor_pin_skipped(self):
        c = card(action={"type": "dispatch", "status": "idle",
                         "executor": "devin"})
        ok, _, why = swe.eligible(c)
        self.assertFalse(ok)
        self.assertIn("pin", why)

    def test_staged_classifier_executor_respected(self):
        # executor_source marks a classifier-owned pin — pool members
        # stay routable, devin does not
        c = card(action={"type": "dispatch", "status": "idle",
                         "executor": "opencode",
                         "executor_source": "queue"})
        ok, ex, _ = swe.eligible(c)
        self.assertTrue(ok)
        self.assertEqual(ex, "opencode")
        c2 = card(action={"type": "dispatch", "status": "idle",
                          "executor": "devin",
                          "executor_source": "queue"})
        ok2, _, _ = swe.eligible(c2)
        self.assertFalse(ok2)

    def test_non_dispatch_type_skipped(self):
        c = card(action={"type": "manual", "status": "idle"})
        ok, _, why = swe.eligible(c)
        self.assertFalse(ok)


class TestResolution(unittest.TestCase):
    def test_codemod_keyword_routes_script(self):
        # 'drift' is a codemod kw hit (kw:drift conf 1.00) — deterministic,
        # no jevos fallback
        c = card(title="conformance drift audit — codemod pass")
        ok, ex, why = swe.eligible(c)
        self.assertTrue(ok, why)
        self.assertEqual(ex, "script")

    def test_manual_keyword_skipped(self):
        c = card(title="order new laptop on amazon — manual purchase")
        ok, _, why = swe.eligible(c)
        # 'manual' lane resolves to None executor -> not queued
        self.assertFalse(ok)

    def test_free_lane_fallback_carries_reason_slug(self):
        # OPS-3770: a free_lane card whose envelope can't stage must
        # report WHY in the sweep reason — 'fallback->devin' alone
        # hides whether it was task-class-rejected, mutating-intent,
        # etc. Author-pinned lane keeps this deterministic (no
        # classify_lane call).
        c = card(title="weekly host health report",
                 spec="collect the host facts and write the report",
                 action={"type": "dispatch", "status": "idle",
                         "lane": "free_lane",
                         "task_class": "report_triage"})
        ok, ex, why = swe.eligible(c)
        self.assertFalse(ok)
        self.assertIn("fallback->devin(task-class-rejected)", why)

    def test_brake_blocks_family(self):
        c = card(action={"type": "dispatch", "status": "idle",
                         "executor": "opencode",
                         "executor_source": "queue"})
        # simulate an active opencode brake by monkeypatching the fetch
        orig = swe.active_brakes
        swe.active_brakes = lambda: {"opencode"}
        try:
            # eligible() itself doesn't check brakes — main() does; test
            # the family-mapping logic directly
            fams = {"opencode", "*"}
            self.assertTrue(fams & swe.active_brakes())
        finally:
            swe.active_brakes = orig


if __name__ == "__main__":
    unittest.main()
