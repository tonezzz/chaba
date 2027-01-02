"""iteration_retro.py — Phase-4 metrics over the shadow ledger."""
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "board"))
import iteration_retro as retro  # noqa: E402


def _tick(at, plan):
    return {"iteration": 1, "at": at, "api": "test", "duration_s": 1,
            "mode": "shadow",
            "sources": {"queue": {"ok": True}},
            "decision": {"at": at, "plan": plan, "summary": {}}}


class Retro(unittest.TestCase):
    def test_adoption_and_latency(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "iterations.jsonl"
            recs = [
                _tick("2027-01-01T10:00:00+07:00", [
                    {"id": "a", "kind": "dispatch-candidate",
                     "verdict": "would-queue", "executor": "devin",
                     "carried": 0},
                    {"id": "b", "kind": "queued", "verdict": "observe",
                     "executor": "devin", "carried": 0}]),
                _tick("2027-01-01T10:15:00+07:00", [
                    {"id": "a", "kind": "queued", "verdict": "observe",
                     "executor": "devin", "carried": 1},
                    {"id": "b", "kind": "claimed", "verdict": "observe",
                     "executor": "devin", "carried": 0}]),
                _tick("2027-01-01T10:30:00+07:00", [
                    {"id": "a", "kind": "claimed", "verdict": "observe",
                     "executor": "opencode", "carried": 0},
                    {"id": "b", "kind": "claimed", "verdict": "observe",
                     "executor": "devin", "carried": 0}]),
            ]
            p.write_text("\n".join(json.dumps(r) for r in recs))
            rep = retro.analyze(retro.load_ledger(p))
        self.assertEqual(rep["ticks"], 3)
        self.assertEqual(rep["would_queue"]["adopted"], 1)
        self.assertEqual(rep["would_queue"]["ignored"], 0)
        lat = rep["claim_latency_min"]
        self.assertEqual(lat["devin"]["n"], 1)   # b claimed by devin
        self.assertEqual(lat["opencode"]["n"], 1)  # a claimed by opencode
        self.assertEqual(rep["executor_changes_queued"], [])

    def test_empty_ledger_window(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "iterations.jsonl"
            p.write_text("")
            self.assertEqual(retro.load_ledger(p), [])

    def test_subline_stats(self):
        # decision.summary.subline_runs (per-tick status) + kind=subline
        # plan items -> per-sub-line proposals/due/last_run stats.
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "iterations.jsonl"
            t1 = _tick("2027-01-02T05:10:00+07:00", [
                {"id": "__sublime__:intake-services/hygiene",
                 "kind": "subline", "verdict": "would-run-subline",
                 "line": "intake-services/hygiene",
                 "subline": {"key": "intake-services/hygiene",
                             "id": "hygiene", "cadence": "daily",
                             "jobs": ["hygiene-job"],
                             "basis": "emit_run", "last_run": None,
                             "last_rc": None, "run_hosts": []}}])
            t1["decision"]["summary"] = {"subline_runs": [
                {"key": "intake-services/hygiene", "id": "hygiene",
                 "line": "intake-services/hygiene", "cadence": "daily",
                 "jobs": ["hygiene-job"], "due": True,
                 "basis": "emit_run", "last_run": None, "last_rc": None,
                 "run_hosts": [], "jobs_seen": 0}]}
            t2 = _tick("2027-01-02T05:15:00+07:00", [])
            t2["decision"]["summary"] = {"subline_runs": [
                {"key": "intake-services/hygiene", "id": "hygiene",
                 "line": "intake-services/hygiene", "cadence": "daily",
                 "jobs": ["hygiene-job"], "due": False,
                 "basis": "emit_run",
                 "last_run": "2027-01-02T05:12:00+07:00", "last_rc": 0,
                 "run_hosts": ["idc03", "tony_dell"], "jobs_seen": 1}]}
            p.write_text("\n".join(json.dumps(r) for r in (t1, t2)))
            rep = retro.analyze(retro.load_ledger(p))
        sl = rep["sublines"]["intake-services/hygiene"]
        self.assertEqual(sl["proposals"], 1)
        self.assertEqual(sl["ticks_seen"], 2)
        self.assertEqual(sl["due_ticks"], 1)
        self.assertEqual(sl["first_due_at"],
                         "2027-01-02T05:10:00+07:00")
        self.assertEqual(sl["last_run"], "2027-01-02T05:12:00+07:00")
        self.assertEqual(sl["last_rc"], 0)
        self.assertEqual(sl["run_hosts"], ["idc03", "tony_dell"])
        self.assertEqual(sl["basis"], "emit_run")
        # render smoke — section present, no crash on None fields
        text = retro.render(rep)
        self.assertIn("sub-lines (between-iteration)", text)
        self.assertIn("intake-services/hygiene", text)


if __name__ == "__main__":
    unittest.main()
