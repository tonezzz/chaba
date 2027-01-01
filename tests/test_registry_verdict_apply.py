"""Unit tests for scripts/trading/registry_verdict_apply.py.

Covers verdict->status mapping, transition guards (live/terminal/demote),
and idempotent dry-run vs --write. Zero network.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "registry_verdict_apply.py"

spec = importlib.util.spec_from_file_location("registry_verdict_apply", SCRIPT)
rva = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rva)


def _registry():
    return {"strategies": [
        {"id": "cand-a", "status": "candidate"},
        {"id": "cand-b", "status": "candidate"},
        {"id": "paper-c", "status": "incubate-paper"},
        {"id": "live-d", "status": "live"},
        {"id": "dead-e", "status": "dead"},
        {"id": "rej-f", "status": "reject"},
    ]}


def _scorecard(path: Path, rows):
    path.write_text(json.dumps({
        "schema_version": "trading-strategy-scorecard/v1",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "data": {"path": "x", "end": "2026-01-01"},
        "strategies": rows,
    }))
    return path


def _row(sid, verdict, dh="abc123"):
    return {"id": sid, "name": sid, "wave": None, "horizon": "H1-week",
            "status": "candidate", "definition_hash": dh,
            "evidence": {"window": ["2025-01-01", "2025-12-31"],
                         "total_ret_pct": 1.0, "cagr_pct": 1.0,
                         "sharpe": 0.1, "maxdd_pct": -5.0,
                         "benchmark": "x"},
            "verdict": verdict, "verification": "IS",
            "stress_episodes": "n/a"}


class RegistryVerdictApply(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _plan(self, docs, **kw):
        paths = []
        for i, rows in enumerate(docs):
            paths.append(_scorecard(self.root / f"s{i}.json", rows))
        return rva.plan_transitions(paths, _registry(),
                                    kw.get("resurrect", False),
                                    kw.get("demote", False))

    def test_candidate_to_reject_and_incubate(self):
        plan = self._plan([[_row("cand-a", "reject"),
                            _row("cand-b", "incubate")]])
        got = {a["strategy"]: a["to"] for a in plan["apply"]}
        self.assertEqual(got, {"cand-a": "reject", "cand-b": "incubate-paper"})

    def test_live_never_touched(self):
        plan = self._plan([[_row("live-d", "reject"),
                            _row("live-d", "dead")]])
        self.assertEqual(plan["apply"], [])
        self.assertEqual(len(plan["refuse"]), 2)

    def test_terminal_relabel_refused(self):
        plan = self._plan([[_row("dead-e", "reject"),
                            _row("rej-f", "dead")]])
        self.assertEqual(plan["apply"], [])
        self.assertTrue(all("terminal re-label" in r["reason"]
                            for r in plan["skip"]))

    def test_resurrect_needs_flag(self):
        plan = self._plan([[_row("dead-e", "incubate")]])
        self.assertEqual(plan["apply"], [])
        self.assertIn("allow-resurrect", plan["refuse"][0]["reason"])
        plan2 = self._plan([[_row("dead-e", "incubate")]], resurrect=True)
        self.assertEqual(plan2["apply"][0]["to"], "incubate-paper")

    def test_demote_needs_flag(self):
        plan = self._plan([[_row("paper-c", "reject")]])
        self.assertEqual(plan["apply"], [])
        self.assertIn("allow-demote", plan["refuse"][0]["reason"])
        plan2 = self._plan([[_row("paper-c", "reject")]], demote=True)
        self.assertEqual(plan2["apply"][0]["to"], "reject")

    def test_idempotent_same_status(self):
        plan = self._plan([[_row("rej-f", "reject")]])
        self.assertEqual(plan["apply"], [])
        self.assertIn("already", plan["skip"][0]["reason"])

    def test_apply_plan_write(self):
        reg = _registry()
        plan = {"apply": [{"strategy": "cand-a", "verdict": "incubate",
                           "from": "candidate", "to": "incubate-paper",
                           "source": "s.json", "definition_hash": "h"}],
                "skip": [], "refuse": [], "warnings": []}
        changes = rva.apply_plan(plan, reg, write=True)
        self.assertEqual(len(changes), 1)
        entry = next(s for s in reg["strategies"] if s["id"] == "cand-a")
        self.assertEqual(entry["status"], "incubate-paper")
        self.assertEqual(entry["decision"]["verdict"], "incubate")
        # dry-run does not mutate
        reg2 = _registry()
        rva.apply_plan(plan, reg2, write=False)
        self.assertEqual(reg2["strategies"][0]["status"], "candidate")

    def test_tournament_verdicts_map(self):
        doc = {"schema_version": "god-wave/v1",
               "candidates": [{"id": "e1", "strategy_id": "cand-a"}],
               "verdicts": {"e1": "reject"}}
        p = self.root / "wave.json"
        p.write_text(json.dumps(doc))
        plan = rva.plan_transitions([p], _registry(), False, False)
        self.assertEqual(plan["apply"][0]["strategy"], "cand-a")
        self.assertEqual(plan["apply"][0]["to"], "reject")


if __name__ == "__main__":
    unittest.main()
