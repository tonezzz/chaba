"""trl_stage gate + registry-writeback logic — synthetic coverage only.

Loads scripts/trading/trl_stage.py by path (same convention as
tests/test_candle_screen.py) and exercises the real
docs/ssot/trading-lifecycle.yml stage defs against synthetic artifacts
and a minimal strategy-registry fixture. No repo data, no network.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "trl_stage.py"

spec = importlib.util.spec_from_file_location("trl_stage", SCRIPT)
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)

LIFECYCLE = t.load_lifecycle()
REGISTRY = t.load_json(t.REGISTRY_PATH)


def artifact(stage=1, verdict="pass", strategy="stock-mom6",
             card="test-card", **over):
    art = {
        "schema_version": "trl-stage-artifact/v1",
        "card": card,
        "strategy": strategy,
        "stage": stage,
        "verdict": verdict,
        "metrics": {"edge": 0.012, "n_cells": 42},
        "reproduce_cmd": "python3 experiments/x.py",
        "data_snapshot": {"window": ["2016-01-01", "2026-12-14"],
                          "sources": ["set_pit_stocks"]},
        "cost_model_version": "flat-15bps-side",
        "created": "2026-12-15",
    }
    art.update(over)
    return art


class TestValidateArtifact(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(t.validate_artifact(artifact(), LIFECYCLE), [])

    def test_missing_field(self):
        a = artifact()
        del a["metrics"]
        errs = t.validate_artifact(a, LIFECYCLE)
        self.assertTrue(any("metrics" in e for e in errs))

    def test_bad_verdict(self):
        errs = t.validate_artifact(artifact(verdict="maybe"), LIFECYCLE)
        self.assertTrue(any("verdict" in e for e in errs))

    def test_bad_cost_model(self):
        errs = t.validate_artifact(
            artifact(cost_model_version="magic-cost"), LIFECYCLE)
        self.assertTrue(any("cost_model_version" in e for e in errs))

    def test_filename_stage_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "stage-3.json"
            p.write_text(json.dumps(artifact(stage=1)))
            errs = t.validate_artifact(artifact(stage=1), LIFECYCLE,
                                       artifact_path=p)
            self.assertTrue(any("stage-3" in e for e in errs))


class TestIdeaGate(unittest.TestCase):
    def test_pass_requires_graveyard(self):
        a = artifact(stage=0, verdict="pass",
                     metrics={"edge": "hypothesis"})
        res = t.check_gate(a, LIFECYCLE)
        self.assertFalse(res["advance"])
        self.assertTrue(any("graveyard_search" in r for r in res["reasons"]))

    def test_pass_with_graveyard_advances(self):
        a = artifact(stage=0, verdict="pass", metrics={
            "graveyard_search": {
                "query": "small-cap momentum thailand",
                "backend": "weaviate:trading-verdicts",
                "not_a_rerun_justification": "mom12 sector-level, not "
                                             "stock-level mom6 family",
            }})
        res = t.check_gate(a, LIFECYCLE)
        self.assertTrue(res["advance"], res["reasons"])
        self.assertEqual(res["stage_id"], "idea")

    def test_dead_idea_is_terminal(self):
        a = artifact(stage=0, verdict="dead",
                     metrics={"graveyard_search": {"query": "x",
                                                   "not_a_rerun_justification": "y"}})
        res = t.check_gate(a, LIFECYCLE)
        self.assertTrue(res["terminal"])
        self.assertFalse(res["advance"])


class TestStageGates(unittest.TestCase):
    def test_screen_pass_advances(self):
        res = t.check_gate(artifact(stage=1, verdict="pass"), LIFECYCLE)
        self.assertTrue(res["advance"], res["reasons"])

    def test_screen_dead_terminal_no_advance(self):
        res = t.check_gate(artifact(stage=1, verdict="dead"), LIFECYCLE)
        self.assertTrue(res["terminal"])
        self.assertFalse(res["advance"])

    def test_screen_requires_a_result_metric(self):
        a = artifact(stage=1, verdict="pass", metrics={"note": "ran it"})
        res = t.check_gate(a, LIFECYCLE)
        self.assertFalse(res["advance"])
        self.assertTrue(any("any_of_metrics" in c["check"]
                            for c in res["checks"] if not c["ok"]))

    def test_pit_requires_pit_evidence(self):
        a = artifact(stage=2, verdict="pass", metrics={"edge": 0.01})
        res = t.check_gate(a, LIFECYCLE)
        self.assertFalse(res["advance"])
        a["metrics"]["pit_total_ret_pct"] = 28.9
        res = t.check_gate(a, LIFECYCLE)
        self.assertTrue(res["advance"], res["reasons"])

    def test_cost_pass_on_flat_model_downgrades(self):
        a = artifact(stage=3, verdict="pass",
                     cost_model_version="flat-15bps-side",
                     metrics={"pit_total_ret_pct": 1.0})
        res = t.check_gate(a, LIFECYCLE)
        self.assertTrue(res["advance"])       # still advances
        self.assertTrue(res["downgraded"])
        self.assertEqual(res["effective_verdict"], "marginal")

    def test_cost_pass_on_v2_not_downgraded(self):
        a = artifact(stage=3, verdict="pass",
                     cost_model_version="cost-model-v2",
                     metrics={"pit_total_ret_pct": 1.0,
                              "cost_drag_pp_yr": 0.68})
        res = t.check_gate(a, LIFECYCLE)
        self.assertTrue(res["advance"], res["reasons"])
        self.assertFalse(res["downgraded"])

    def test_verdict_stage_requires_decision_rationale(self):
        a = artifact(stage=6, verdict="dead",
                     decision_rationale="four independent failures")
        res = t.check_gate(a, LIFECYCLE, registry=REGISTRY)
        # dead is terminal: no advance, but writeback path is separate
        self.assertFalse(res["advance"])
        self.assertTrue(res["terminal"])

    def test_fail_is_rework_not_terminal(self):
        a = artifact(stage=1, verdict="fail")
        res = t.check_gate(a, LIFECYCLE)
        self.assertFalse(res["advance"])
        self.assertFalse(res["terminal"])
        self.assertTrue(any("rework" in r for r in res["reasons"]))

    def test_unknown_stage(self):
        res = t.check_gate(artifact(stage=99, verdict="pass"), LIFECYCLE)
        self.assertIsNone(res["advance"])


class TestNextPayload(unittest.TestCase):
    def test_payload_shape(self):
        a = artifact(stage=1, verdict="pass", strategy="sector-mom12")
        gate = t.check_gate(a, LIFECYCLE)
        p = t.next_stage_payload(a, LIFECYCLE, gate=gate,
                                 target_host="idc03")
        self.assertTrue(p["id"].startswith("trl-sector-mom12-s2-"))
        self.assertEqual(p["action"]["type"], "dispatch")
        self.assertEqual(p["action"]["repo"], "chaba")
        self.assertEqual(p["action"]["target_host"], "idc03")
        self.assertEqual(p["program"], "trading-lifecycle")
        self.assertEqual(p["on_exists"], "queue")
        self.assertIn("stage-2.json", p["spec"])
        self.assertIn("trl_stage.py validate", p["spec"])
        self.assertEqual(p["trl"]["stage"], 2)

    def test_terminal_stage_no_payload(self):
        a = artifact(stage=8, verdict="pass")
        p = t.next_stage_payload(a, LIFECYCLE)
        # stage 9 does not exist -> error payload
        self.assertIs(p.get("ok"), False)
        self.assertIn("error", p)

    def test_gate_blocks_next_on_dead(self):
        a = artifact(stage=1, verdict="dead")
        gate = t.check_gate(a, LIFECYCLE)
        self.assertFalse(gate["advance"])


class TestRegistryApply(unittest.TestCase):
    def _reg(self):
        return copy.deepcopy(REGISTRY)

    def _art6(self, verdict="dead", strategy="stock-mom6", **over):
        return artifact(stage=6, verdict=verdict, strategy=strategy,
                        card="edge-exhaust-mom6-pit-verify",
                        decision_rationale="stress battery failed on "
                                           "four independent axes",
                        evidence=["docs/reports/edge-exhaust/"
                                  "mom6-pit-2026-12-15.md"], **over)

    def test_dead_writes_status_and_decision(self):
        reg = self._reg()
        art = self._art6()
        res = t.apply_verdict(art, reg,
                              "docs/reports/trading-lifecycle/x/stage-6.json",
                              write=True)
        self.assertTrue(res["ok"], res.get("error"))
        entry = next(s for s in reg["strategies"] if s["id"] == "stock-mom6")
        self.assertEqual(entry["status"], "dead")
        self.assertEqual(entry["decision"]["outcome"], "retire")
        self.assertEqual(entry["decision"]["trl_stage"], 6)
        self.assertTrue(any("stage-6.json" in n
                            for n in entry["execution_notes"]))

    def test_pass_moves_to_incubate_paper(self):
        reg = self._reg()
        # use a strategy currently incubate-paper -> stays consistent
        art = self._art6(verdict="pass", strategy="sector-mom12")
        res = t.apply_verdict(art, reg, "x/stage-6.json", write=True)
        self.assertTrue(res["ok"], res.get("error"))
        entry = next(s for s in reg["strategies"]
                     if s["id"] == "sector-mom12")
        self.assertEqual(entry["status"], "incubate-paper")
        self.assertEqual(entry["decision"]["outcome"], "incubate")

    def test_fail_refused(self):
        res = t.apply_verdict(self._art6(verdict="fail"), self._reg(),
                              "x/stage-6.json")
        self.assertFalse(res["ok"])
        self.assertIn("rework", res["error"])

    def test_non_stage6_refused(self):
        res = t.apply_verdict(artifact(stage=5, verdict="dead"),
                              self._reg(), "x/stage-5.json")
        self.assertFalse(res["ok"])
        self.assertIn("stage-6", res["error"])

    def test_unknown_strategy_refused(self):
        res = t.apply_verdict(self._art6(strategy="no-such-strat"),
                              self._reg(), "x/stage-6.json")
        self.assertFalse(res["ok"])
        self.assertIn("not in strategy-registry", res["error"])

    def test_resurrect_guard(self):
        reg = self._reg()
        art = self._art6(verdict="pass", strategy="stock-mom6")
        res = t.apply_verdict(art, reg, "x/stage-6.json", write=True)
        self.assertFalse(res["ok"])
        self.assertIn("resurrect", res["error"])
        res2 = t.apply_verdict(art, reg, "x/stage-6.json", write=True,
                               allow_resurrect=True)
        self.assertTrue(res2["ok"], res2.get("error"))

    def test_live_status_refused(self):
        reg = self._reg()
        for s in reg["strategies"]:
            if s["id"] == "stock-mom6":
                s["status"] = "live"
        res = t.apply_verdict(self._art6(verdict="dead"), reg,
                              "x/stage-6.json", write=True)
        self.assertFalse(res["ok"])
        self.assertIn("LIVE", res["error"])

    def test_idempotent_second_apply(self):
        reg = self._reg()
        art = self._art6()
        rel = "docs/reports/trading-lifecycle/x/stage-6.json"
        t.apply_verdict(art, reg, rel, write=True)
        res2 = t.apply_verdict(art, reg, rel, write=True)
        self.assertTrue(res2["ok"])
        self.assertEqual(res2["changes"], [])
        self.assertTrue(res2["warnings"])

    def test_registry_override_status(self):
        reg = self._reg()
        art = self._art6(registry={"status": "reject",
                                    "status_reason": "screened-negative",
                                    "outcome": "reject"})
        res = t.apply_verdict(art, reg, "x/stage-6.json", write=True)
        self.assertTrue(res["ok"])
        entry = next(s for s in reg["strategies"] if s["id"] == "stock-mom6")
        self.assertEqual(entry["status"], "reject")
        self.assertEqual(entry["status_reason"], "screened-negative")
        self.assertEqual(entry["decision"]["outcome"], "reject")


if __name__ == "__main__":
    unittest.main()
