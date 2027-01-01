"""Tests for scripts/devnest/opencode-feedstock.py (OPS-3940)."""
from __future__ import annotations

import datetime as dt
import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/opencode-feedstock.py"

spec = importlib.util.spec_from_file_location("opencode_feedstock", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["opencode_feedstock"] = mod
spec.loader.exec_module(mod)


class FeedstockTest(unittest.TestCase):
    def test_every_template_builds_valid_free_lane_envelope(self):
        self.assertGreaterEqual(len(mod.FEEDSTOCK_TEMPLATES), 8)
        for tmpl in mod.FEEDSTOCK_TEMPLATES:
            prof = mod.ocp.load_profile(tmpl["profile"])
            card = mod.build_candidate_card(tmpl, "idc02", prof=prof)
            errs = mod.validate_candidate(card, prof)
            self.assertEqual(errs, [], f"{tmpl['id']} invalid: {errs}")
            env = card["action"]["lane_envelope"]
            self.assertEqual(card["action"]["artifact"], env["artifact"]["path"])
            self.assertIn(env["task_class"], mod.ALLOWED_TASK_CLASSES)
            self.assertTrue(env["unattended"])

    def test_mutating_or_deploy_candidate_rejected(self):
        tmpl = dict(mod.FEEDSTOCK_TEMPLATES[0])
        prof = mod.ocp.load_profile(tmpl["profile"])
        card = mod.build_candidate_card(tmpl, "idc02", prof=prof)
        card["action"]["lane_envelope"]["task_class"] = "deploy"
        card["action"]["lane_envelope"]["allowed_paths"] = ["ansible/"]
        card["action"]["lane_envelope"]["rollback"] = {"kind": "git_revert"}
        errs = mod.validate_candidate(card, prof)
        self.assertTrue(any("disallowed task_class" in e for e in errs))
        self.assertTrue(any("disallowed allowed_path" in e for e in errs))
        self.assertTrue(any("rollback.kind" in e for e in errs))

    def test_select_candidates_respects_cap_target_and_dedup(self):
        uncapped_q = {
            "hosts": {"idc02": {"stale": False}},
            "queued": [],
            "claimed": [],
        }
        p_uncapped = mod.select_candidates(uncapped_q, [], target_queued=3)
        self.assertFalse(p_uncapped["metered_capped"])
        self.assertEqual(p_uncapped["to_create"], [])

        capped_q = {
            "hosts": {"idc02": {"stale": False}, "con01": {"stale": False}},
            "queued": [
                {
                    "id": "some-devin-card",
                    "lane": "devin",
                    "blocked": {"idc02": "fleet devin daily completed cap reached (500m)"},
                },
                {
                    "id": "existing-oc",
                    "lane": "free_lane",
                    "executor": "opencode",
                    "lane_envelope": {"stage": "S1"},
                },
            ],
            "claimed": [],
        }
        now = dt.datetime.now(dt.timezone.utc)
        cards = [
            {"id": "oc-feed-ssot-refs-audit", "column": "backlog"},
            {
                "id": "oc-feed-playbooks-limit-audit",
                "column": "done",
                "auto_close": {"at": (now - dt.timedelta(days=1)).isoformat()},
            },
        ]
        plan = mod.select_candidates(capped_q, cards, target_queued=3, cooldown_days=7)
        self.assertTrue(plan["metered_capped"])
        self.assertEqual(plan["queued_opencode"], 1)
        self.assertEqual(plan["needed"], 2)
        ids = [c["id"] for c in plan["to_create"]]
        self.assertEqual(len(ids), 2)
        self.assertNotIn("oc-feed-ssot-refs-audit", ids)
        self.assertNotIn("oc-feed-playbooks-limit-audit", ids)
        # Round-robins across online hosts
        hosts = [c["action"]["lane_envelope"]["target_host"] for c in plan["to_create"]]
        self.assertEqual(hosts, ["idc02", "con01"])

    def test_force_bypasses_cap_check(self):
        q = {"hosts": {"idc02": {"stale": False}}, "queued": [], "claimed": []}
        plan = mod.select_candidates(q, [], target_queued=2, force=True)
        self.assertFalse(plan["metered_capped"])
        self.assertEqual(len(plan["to_create"]), 2)

    def test_always_on_tops_up_queue_without_cap(self):
        # steady-state mode (timer --always): an uncapped queue below
        # target still gets topped up; metered_capped stays False as
        # telemetry only
        q = {"hosts": {"idc02": {"stale": False}}, "queued": [], "claimed": []}
        plan = mod.select_candidates(q, [], target_queued=2, always_on=True)
        self.assertFalse(plan["metered_capped"])
        self.assertTrue(plan["always_on"])
        self.assertEqual(len(plan["to_create"]), 2)
        # ...but a full queue still no-ops
        full_q = {"hosts": {"idc02": {"stale": False}},
                  "queued": [{"id": f"oc-{i}", "lane": "free_lane",
                              "executor": "opencode",
                              "lane_envelope": {"stage": "S1"}}
                             for i in range(2)],
                  "claimed": []}
        plan2 = mod.select_candidates(full_q, [], target_queued=2,
                                      always_on=True)
        self.assertEqual(plan2["to_create"], [])


if __name__ == "__main__":
    unittest.main()
