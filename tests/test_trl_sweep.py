"""trl_sweep stage-map / stall / tripwire logic — synthetic coverage.

Loads scripts/trading/trl_sweep.py by path (same convention as
tests/test_trl_stage.py) and exercises map_card / detect_gaps /
build_stage_map / tripwire_fired / next_stage_actions against a tmp
repo fixture + synthetic cards. No network, no board-api.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "trl_sweep.py"

spec = importlib.util.spec_from_file_location("trl_sweep", SCRIPT)
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)

LIFECYCLE = t.trl_stage.load_lifecycle()
TODAY = date(2026, 12, 19)


def artifact(stage=1, verdict="pass", strategy="stock-mom6",
             card="test-card", created="2026-12-18", **over):
    art = {
        "schema_version": "trl-stage-artifact/v1",
        "card": card,
        "strategy": strategy,
        "stage": stage,
        "verdict": verdict,
        "metrics": {"edge": 0.012},
        "reproduce_cmd": "python3 experiments/x.py",
        "data_snapshot": {"window": ["2016-01-01", "2026-12-14"],
                          "sources": ["set_pit_stocks"]},
        "cost_model_version": "flat-15bps-side",
        "created": created,
    }
    art.update(over)
    return art


def write_artifacts(repo: Path, card_id: str, arts: dict[int, dict]):
    d = repo / "docs" / "reports" / "trading-lifecycle" / card_id
    d.mkdir(parents=True, exist_ok=True)
    for n, a in arts.items():
        (d / f"stage-{n}.json").write_text(json.dumps(a))


def card(cid, column="backlog", program=None, title=None, updated="2026-12-18"):
    return {"id": cid, "column": column, "program": program,
            "title": title or cid, "updated": updated}


class TestScope(unittest.TestCase):
    def test_prefixes(self):
        for cid in ("trading-x", "edge-exhaust-x", "signal-geom-x",
                    "vi-x", "trl-x"):
            self.assertTrue(t.in_scope(card(cid)), cid)
        self.assertFalse(t.in_scope(card("ada-voice-x")))
        self.assertFalse(t.in_scope(card("kanban-x")))

    def test_infra(self):
        self.assertTrue(t.is_infra(card("trl-sweep-job",
                                       program="trading-lifecycle")))
        self.assertTrue(t.is_infra(card("trading-lifecycle-program")))
        self.assertTrue(t.is_infra(card("edge-exhaust-program")))
        self.assertTrue(t.is_infra(
            card("edge-exhaust-gate-4-tooling-shared-purge")))
        self.assertTrue(t.is_infra(card("vi-paper-monitor-x")))
        self.assertTrue(t.is_infra(
            card("edge-exhaust-signal-geometry",
                 title="Signal-geometry program: freq features")))
        # prose titles must not trip the keyword match
        self.assertFalse(t.is_infra(
            card("edge-exhaust-sector-mom12-pit",
                 title="Edge-exhaustion: bias audit + PIT gating")))
        self.assertFalse(t.is_infra(card("edge-exhaust-mom6-pit-verify")))


class TestDetectGaps(unittest.TestCase):
    def test_retrofit_prefix_covered(self):
        arts = {2: artifact(2, retrofit=True),
                3: artifact(3, retrofit=True)}
        self.assertEqual(t.detect_gaps(arts), [])

    def test_inter_artifact_gap(self):
        # sector-mom12 shape: {2,3,6,7} retrofit -> 4,5 owed
        arts = {n: artifact(n, retrofit=True)
                for n in (2, 3, 6, 7)}
        self.assertEqual(t.detect_gaps(arts), [4, 5])

    def test_terminal_shortcut_excused(self):
        arts = {1: artifact(1, verdict="dead", retrofit=True),
                6: artifact(6, verdict="dead", retrofit=True)}
        self.assertEqual(t.detect_gaps(arts), [])

    def test_dead_frontier_no_gaps(self):
        arts = {3: artifact(3, verdict="pass"),
                6: artifact(6, verdict="dead")}
        self.assertEqual(t.detect_gaps(arts), [])

    def test_non_retrofit_early_gap_flagged(self):
        arts = {2: artifact(2), 3: artifact(3)}
        self.assertEqual(t.detect_gaps(arts), [0, 1])


class TestMapCard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_awaiting_entry(self):
        row = t.map_card(card("edge-exhaust-new-idea"), self.repo,
                         LIFECYCLE, {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "awaiting-entry")
        self.assertEqual(row["stage"], 0)

    def test_legacy_done(self):
        row = t.map_card(card("edge-exhaust-old", column="done"),
                         self.repo, LIFECYCLE, {"strategies": []},
                         TODAY, 7)
        self.assertEqual(row["status"], "legacy")

    def test_infra_row(self):
        row = t.map_card(card("trl-sweep-job",
                              program="trading-lifecycle"),
                         self.repo, LIFECYCLE, {"strategies": []},
                         TODAY, 7)
        self.assertEqual(row["status"], "infra")

    def test_advance_owed(self):
        write_artifacts(self.repo, "edge-exhaust-x",
                        {1: artifact(1, card="edge-exhaust-x",
                                     created="2026-12-18",
                                     retrofit=True)})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "advance-owed")
        self.assertEqual(row["next_stage"], 2)
        self.assertEqual(row["owed_stages"], [2])

    def test_stalled_after_horizon(self):
        write_artifacts(self.repo, "edge-exhaust-x",
                        {1: artifact(1, card="edge-exhaust-x",
                                     created="2026-12-01")})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "stalled")
        self.assertEqual(row["days_in_stage"], 18)

    def test_dead_verdict_terminal(self):
        write_artifacts(self.repo, "edge-exhaust-x",
                        {6: artifact(6, verdict="dead",
                                     card="edge-exhaust-x")})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "terminal")

    def test_dead_below_verdict_owes_shortcut(self):
        write_artifacts(self.repo, "edge-exhaust-x",
                        {5: artifact(5, verdict="dead",
                                     card="edge-exhaust-x")})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "advance-owed")
        self.assertEqual(row["next_stage"], 6)

    def test_gate_blocked_in_progress(self):
        # stage-7 marginal with 1 OOS day: gate blocks on min_paper_days
        write_artifacts(self.repo, "edge-exhaust-x",
                        {7: artifact(7, verdict="marginal",
                                     card="edge-exhaust-x",
                                     retrofit=True,
                                     metrics={"paper_oos_days": 1})})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "in-progress")

    def test_gap_card_in_progress_with_owed_gaps(self):
        # sector-mom12 shape
        write_artifacts(
            self.repo, "edge-exhaust-x",
            {2: artifact(2, card="edge-exhaust-x", retrofit=True),
             3: artifact(3, card="edge-exhaust-x", retrofit=True),
             6: artifact(6, verdict="marginal", card="edge-exhaust-x",
                         retrofit=True),
             7: artifact(7, verdict="marginal", card="edge-exhaust-x",
                         retrofit=True,
                         metrics={"paper_oos_days": 1})})
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "in-progress")
        self.assertEqual(row["gap_stages"], [4, 5])
        self.assertEqual(row["owed_stages"], [4, 5])

    def test_invalid_artifact_warns_not_fakes(self):
        d = self.repo / "docs/reports/trading-lifecycle/edge-exhaust-x"
        d.mkdir(parents=True)
        (d / "stage-1.json").write_text("{not json")
        row = t.map_card(card("edge-exhaust-x"), self.repo, LIFECYCLE,
                         {"strategies": []}, TODAY, 7)
        self.assertEqual(row["status"], "awaiting-entry")
        self.assertTrue(row["warnings"])


class TestBuildStageMap(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_counts_and_ratio(self):
        write_artifacts(self.repo, "edge-exhaust-old",
                        {1: artifact(1, card="edge-exhaust-old",
                                     created="2026-11-01")})
        write_artifacts(self.repo, "edge-exhaust-new",
                        {1: artifact(1, card="edge-exhaust-new",
                                     created="2026-12-18")})
        cards = [card("edge-exhaust-old"), card("edge-exhaust-new"),
                 card("edge-exhaust-plain"),
                 card("edge-exhaust-done", column="done"),
                 card("trl-sweep-job", program="trading-lifecycle")]
        sm = t.build_stage_map(cards, self.repo, LIFECYCLE,
                               {"strategies": []}, TODAY, 7)
        c = sm["counts"]
        self.assertEqual(c["scanned"], 5)
        self.assertEqual(c["stalled"], 1)
        self.assertEqual(c["mapped"], 3)   # old+new+plain; done=legacy,
        # trl=infra
        self.assertAlmostEqual(c["stall_ratio"], 1 / 3, places=2)


class TestTripwire(unittest.TestCase):
    def test_runtime_trip(self):
        sm = {"counts": {"mapped": 10, "stalled": 0, "stall_ratio": 0.0}}
        fired, reasons = t.tripwire_fired(sm, t.MAX_RUNTIME_S + 1)
        self.assertTrue(fired)
        self.assertTrue(any("runtime" in r for r in reasons))

    def test_stall_ratio_trip(self):
        sm = {"counts": {"mapped": 4, "stalled": 3, "stall_ratio": 0.75}}
        fired, reasons = t.tripwire_fired(sm, 10)
        self.assertTrue(fired)
        self.assertTrue(any("stall ratio" in r for r in reasons))

    def test_clean(self):
        sm = {"counts": {"mapped": 4, "stalled": 1, "stall_ratio": 0.25}}
        fired, _ = t.tripwire_fired(sm, 10)
        self.assertFalse(fired)


class TestNextStageActions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _sm(self, arts, cid="edge-exhaust-x"):
        write_artifacts(self.repo, cid, arts)
        cards = [card(cid)]
        return t.build_stage_map(cards, self.repo, LIFECYCLE,
                                 {"strategies": []}, TODAY, 7)

    def test_files_lowest_owed_only(self):
        # gaps 4,5 -> only stage-4 payload emitted
        arts = {n: artifact(n, card="edge-exhaust-x", retrofit=True)
                for n in (2, 3, 6, 7)}
        sm = self._sm(arts)
        acts = t.next_stage_actions(sm, self.repo, LIFECYCLE,
                                    {"strategies": []}, False, {})
        self.assertEqual(len(acts), 1)
        self.assertIn("-s4-", acts[0]["post"])
        self.assertEqual(acts[0]["payload"]["trl"]["stage"], 4)
        self.assertEqual(acts[0]["result"], "would-file")

    def test_existing_board_id_not_refled(self):
        arts = {1: artifact(1, card="edge-exhaust-x",
                            created="2026-12-18")}
        sm = self._sm(arts)
        acts = t.next_stage_actions(sm, self.repo, LIFECYCLE,
                                    {"strategies": []}, False, {})
        pcid = acts[0]["post"]
        board = {pcid: {"id": pcid, "column": "done"}}
        acts = t.next_stage_actions(sm, self.repo, LIFECYCLE,
                                    {"strategies": []}, False, board)
        self.assertEqual(acts[0]["result"], "exists-done-anomaly")

    def test_terminal_card_no_actions(self):
        arts = {6: artifact(6, verdict="dead", card="edge-exhaust-x")}
        sm = self._sm(arts)
        acts = t.next_stage_actions(sm, self.repo, LIFECYCLE,
                                    {"strategies": []}, False, {})
        self.assertEqual(acts, [])

    def test_live_never_auto_filed(self):
        arts = {7: artifact(7, verdict="pass", card="edge-exhaust-x",
                            metrics={"paper_oos_days": 90,
                                     "paper_excess_vs_bench": 0.05})}
        sm = self._sm(arts)
        acts = t.next_stage_actions(sm, self.repo, LIFECYCLE,
                                    {"strategies": []}, False, {})
        self.assertEqual(acts, [])
        row = sm["rows"][0]
        self.assertEqual(row["status"], "human-gate")


if __name__ == "__main__":
    unittest.main()
