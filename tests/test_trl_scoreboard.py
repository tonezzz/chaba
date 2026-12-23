"""trl_scoreboard fixture tests — strategy x stage funnel rows.

Loads scripts/trading/trl-scoreboard.py by path (same convention as
tests/test_trl_sweep.py / test_trl_stage.py) and exercises
collect_artifacts / build_row / build_data / render_markdown /
registry_only_rows / intake_rows against a tmp repo fixture +
synthetic cards. No network, no board-api.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "trl-scoreboard.py"

spec = importlib.util.spec_from_file_location("trl_scoreboard", SCRIPT)
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)

LIFECYCLE = t.trl_stage.load_lifecycle()
TODAY = date(2026, 12, 22)


def artifact(stage=1, verdict="pass", strategy="stock-mom6",
             card="test-card", created="2026-12-18", metrics=None, **over):
    art = {
        "schema_version": "trl-stage-artifact/v1",
        "card": card,
        "strategy": strategy,
        "stage": stage,
        "verdict": verdict,
        "metrics": metrics if metrics is not None else {"edge": 0.012},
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


def write_registry(repo: Path, strategies: list[dict]):
    p = repo / "experiments" / "trading-strategy-eval"
    p.mkdir(parents=True, exist_ok=True)
    (p / "strategy-registry.json").write_text(json.dumps(
        {"schema_version": 1, "updated": "2026-12-22",
         "strategies": strategies}))


def reg_entry(sid, status="candidate", **over):
    e = {"id": sid, "name": sid, "status": status,
         "registered": "2026-12-14"}
    e.update(over)
    return e


def card(cid, column="backlog", program=None, title=None,
         updated="2026-12-18"):
    return {"id": cid, "column": column, "program": program,
            "title": title or cid, "updated": updated}


# sector-mom12-shaped fixture: PIT pass -> COST pass (v2) -> VERDICT
# marginal -> PAPER marginal with 10 OOS days.
SECTOR_ARTS = {
    2: artifact(2, strategy="sector-mom12", card="edge-exhaust-sector",
                created="2026-12-15",
                metrics={"pit_total_ret_pct": 362.7, "pit_sharpe": 0.56,
                         "excess_vs_bench_pp": 248.5}),
    3: artifact(3, strategy="sector-mom12", card="edge-exhaust-sector",
                created="2026-12-15", cost_model_version="cost-model-v2",
                metrics={"name_v2_sharpe": 0.56}),
    6: artifact(6, verdict="marginal", strategy="sector-mom12",
                card="edge-exhaust-sector", created="2026-12-15",
                metrics={"pit_total_ret_pct": 362.7,
                         "bop_sharpe_pit": 0.56}),
    7: artifact(7, verdict="marginal", strategy="sector-mom12",
                card="edge-exhaust-sector", created="2026-12-15",
                metrics={"paper_oos_days": 10}),
}

# stock-mom6-shaped fixture: STRESS dead -> VERDICT dead shortcut.
MOM6_ARTS = {
    5: artifact(5, verdict="dead", strategy="stock-mom6",
                card="edge-exhaust-mom6", created="2026-12-15",
                metrics={"sharpe_median": 0.0, "sharpe_canonical": 0.22,
                         "canonical_excess_pp": 5.3,
                         "excess_med_pp": -42.19}),
    6: artifact(6, verdict="dead", strategy="stock-mom6",
                card="edge-exhaust-mom6", created="2026-12-15",
                decision_rationale="stress kill",
                metrics={"prior_stages": "STRESS dead (stage-5)",
                         "dsr_note": "deflated Sharpe 0.01"}),
}


class TestCollectArtifacts(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_groups_by_strategy_latest_per_stage(self):
        write_artifacts(self.repo, "edge-exhaust-sector",
                        {2: SECTOR_ARTS[2], 3: SECTOR_ARTS[3]})
        write_artifacts(self.repo, "trl-sector-s4-deadbeef",
                        {4: artifact(4, strategy="sector-mom12",
                                     card="trl-sector-s4-deadbeef",
                                     created="2026-12-20",
                                     metrics={"book_sharpe": 0.4})})
        aggs, warns, card_ids = t.collect_artifacts(self.repo, LIFECYCLE)
        self.assertEqual(warns, [])
        self.assertEqual(card_ids, {"edge-exhaust-sector",
                                    "trl-sector-s4-deadbeef"})
        agg = aggs["sector-mom12"]
        self.assertEqual(set(agg["stages"]), {2, 3, 4})
        self.assertEqual(agg["cards"],
                         {"edge-exhaust-sector", "trl-sector-s4-deadbeef"})
        # stage-2 keeps the only artifact; stage-4 lives under the trl card
        self.assertEqual(agg["stages"][2]["card"], "edge-exhaust-sector")
        self.assertEqual(agg["stages"][4]["card"], "trl-sector-s4-deadbeef")

    def test_latest_created_wins_same_stage(self):
        write_artifacts(self.repo, "edge-exhaust-x",
                        {1: artifact(1, strategy="x", created="2026-12-01"),
                         })
        write_artifacts(self.repo, "edge-exhaust-y",
                        {1: artifact(1, verdict="dead", strategy="x",
                                     card="edge-exhaust-y",
                                     created="2026-12-10")})
        aggs, _, _ = t.collect_artifacts(self.repo, LIFECYCLE)
        self.assertEqual(aggs["x"]["stages"][1]["art"]["verdict"], "dead")
        self.assertEqual(aggs["x"]["stages"][1]["card"], "edge-exhaust-y")

    def test_invalid_artifact_warns_and_skips(self):
        d = self.repo / "docs/reports/trading-lifecycle/edge-exhaust-x"
        d.mkdir(parents=True)
        (d / "stage-1.json").write_text("{not json")
        (d / "stage-2.json").write_text(json.dumps(
            artifact(2, strategy="x", verdict="bogus")))
        aggs, warns, _ = t.collect_artifacts(self.repo, LIFECYCLE)
        self.assertEqual(aggs, {})
        self.assertEqual(len(warns), 2)


class TestBuildRows(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        write_artifacts(self.repo, "edge-exhaust-sector", SECTOR_ARTS)
        write_artifacts(self.repo, "edge-exhaust-mom6", MOM6_ARTS)
        write_artifacts(self.repo, "edge-exhaust-new",
                        {1: artifact(1, strategy="new-idea",
                                     card="edge-exhaust-new",
                                     metrics={"ic": 0.04,
                                              "sharpe": 0.31})})
        write_registry(self.repo, [
            reg_entry("sector-mom12", status="incubate-paper",
                      family="sector-family"),
            reg_entry("stock-mom6", status="dead",
                      status_reason="p-it-artifact"),
            reg_entry("mai-dual-momentum", status="incubate-paper"),
        ])
        self.registry = json.loads(
            (self.repo / "experiments/trading-strategy-eval"
             / "strategy-registry.json").read_text())
        self.data = t.build_data(
            self.repo, LIFECYCLE, self.registry,
            [card("edge-exhaust-sector", column="done"),
             card("edge-exhaust-mom6", column="done"),
             card("edge-exhaust-new"),
             card("edge-exhaust-plain"),
             card("edge-exhaust-old", column="done"),
             card("trl-sweep-job", program="trading-lifecycle")],
            "test", TODAY)
        self.rows = {r["strategy"]: r for r in self.data["rows"]}

    def tearDown(self):
        self._tmp.cleanup()

    def test_stage_desc_sort(self):
        order = [r["strategy"] for r in self.data["rows"]]
        self.assertEqual(order, ["sector-mom12", "stock-mom6", "new-idea"])
        self.assertEqual([r["stage"] for r in self.data["rows"]],
                         [7, 6, 1])

    def test_sector_row_fields(self):
        r = self.rows["sector-mom12"]
        self.assertEqual(r["stage_name"], "PAPER")
        self.assertEqual(r["verdict"], "marginal")
        self.assertEqual(r["family"], "sector-family")
        self.assertEqual(r["registry_status"], "incubate-paper")
        self.assertEqual(r["card"], "edge-exhaust-sector")
        self.assertEqual(r["card_column"], "done")
        # headline metrics: stage-7 has none -> stage-6 sharpe,
        # stage-2 excess
        self.assertEqual(r["metrics"]["sharpe"]["value"], 0.56)
        self.assertEqual(r["metrics"]["sharpe"]["path"], "bop_sharpe_pit")
        self.assertEqual(r["metrics"]["excess"]["value"], 248.5)
        self.assertEqual(r["metrics"]["excess"]["path"],
                         "excess_vs_bench_pp")
        self.assertIsNone(r["metrics"]["ic"])
        # funnel verdicts
        self.assertEqual(r["pit_verdict"], "pass")
        self.assertEqual(r["cost_verdict"], "pass")
        self.assertEqual(r["cost_model_version"], "cost-model-v2")
        # paper age prefers paper_oos_days metric
        self.assertEqual(r["paper_age"],
                         {"days": 10, "source": "paper_oos_days"})
        # stage-7 marginal + 10 < 63 OOS days -> gate hold
        self.assertFalse(r["gate"]["advance"])
        self.assertFalse(r["gate"]["terminal"])
        self.assertTrue(any("paper_oos_days" in x
                            for x in r["gate"]["reasons"]))

    def test_mom6_dead_terminal(self):
        r = self.rows["stock-mom6"]
        self.assertEqual(r["stage"], 6)
        self.assertEqual(r["stage_name"], "VERDICT")
        self.assertEqual(r["verdict"], "dead")
        self.assertTrue(r["gate"]["terminal"])
        self.assertEqual(r["registry_status"], "dead")
        # no stage-2/3 artifacts -> funnel verdicts empty
        self.assertIsNone(r["pit_verdict"])
        self.assertIsNone(r["cost_verdict"])
        self.assertIsNone(r["paper_age"])
        # sharpe falls through dead stage-6 to stage-5 canonical;
        # excess prefers canonical_excess_pp over the grid median
        self.assertEqual(r["metrics"]["sharpe"]["value"], 0.22)
        self.assertEqual(r["metrics"]["sharpe"]["path"],
                         "sharpe_canonical")
        self.assertEqual(r["metrics"]["excess"]["value"], 5.3)
        self.assertEqual(r["metrics"]["excess"]["path"],
                         "canonical_excess_pp")

    def test_unregistered_strategy(self):
        r = self.rows["new-idea"]
        self.assertIsNone(r["registry_status"])
        self.assertEqual(r["family"], None)
        # stage-1 marginal with ic+sharpe metrics -> gate advances
        self.assertTrue(r["gate"]["advance"])
        self.assertEqual(r["metrics"]["ic"]["value"], 0.04)
        self.assertEqual(r["metrics"]["sharpe"]["value"], 0.31)

    def test_registry_only_excludes_artifact_strategies(self):
        ro = {r["strategy"]: r for r in self.data["registry_only"]}
        self.assertNotIn("sector-mom12", ro)
        self.assertNotIn("stock-mom6", ro)
        self.assertIn("mai-dual-momentum", ro)
        self.assertEqual(ro["mai-dual-momentum"]["status"],
                         "incubate-paper")

    def test_intake_split(self):
        it = self.data["intake"]
        ids = [r["id"] for r in it["awaiting_entry"]]
        self.assertIn("edge-exhaust-plain", ids)
        # edge-exhaust-new DOES have artifacts -> excluded from intake
        self.assertNotIn("edge-exhaust-new", ids)
        self.assertNotIn("edge-exhaust-sector", ids)
        self.assertNotIn("trl-sweep-job", ids)    # infra
        # done cards WITH artifacts are in the funnel, not legacy;
        # only edge-exhaust-old (done, no artifacts) is pre-TRL legacy
        self.assertEqual(it["legacy_done"], 1)
        self.assertGreaterEqual(it["infra_excluded"], 1)


class TestRender(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        write_artifacts(self.repo, "edge-exhaust-sector", SECTOR_ARTS)
        write_registry(self.repo, [reg_entry("sector-mom12",
                                             status="incubate-paper")])
        registry = json.loads(
            (self.repo / "experiments/trading-strategy-eval"
             / "strategy-registry.json").read_text())
        self.data = t.build_data(self.repo, LIFECYCLE, registry,
                                 [card("edge-exhaust-sector")],
                                 "test", TODAY)

    def tearDown(self):
        self._tmp.cleanup()

    def test_markdown_columns_and_rows(self):
        md = t.render_markdown(self.data, TODAY, "dry-run")
        for col in ("strategy", "family", "stage", "verdict",
                    "sharpe/excess/IC", "cost-verdict", "pit-verdict",
                    "paper-age", "artifact"):
            self.assertIn(col, md)
        self.assertIn("`sector-mom12`", md)
        self.assertIn("PAPER (s7)", md)
        self.assertIn("pass·v2", md)          # cost-verdict + cmv
        self.assertIn("10d", md)              # paper-age
        self.assertIn("docs/reports/trading-lifecycle/"
                      "edge-exhaust-sector/stage-7.json", md)
        self.assertIn("Registry without TRL artifacts", md)

    def test_registry_only_section_lists_pre_trl(self):
        write_registry(self.repo, [
            reg_entry("sector-mom12", status="incubate-paper"),
            reg_entry("mai-dual-momentum", status="incubate-paper"),
            reg_entry("stock-mom6", status="dead",
                      status_reason="p-it-artifact"),
        ])
        registry = json.loads(
            (self.repo / "experiments/trading-strategy-eval"
             / "strategy-registry.json").read_text())
        data = t.build_data(self.repo, LIFECYCLE, registry, [],
                            "test", TODAY)
        md = t.render_markdown(data, TODAY, "dry-run")
        self.assertIn("`mai-dual-momentum`", md)
        self.assertIn("`stock-mom6`", md)
        # registry-only ordering: incubate-paper before dead
        self.assertLess(md.index("mai-dual-momentum"),
                        md.index("stock-mom6"))

    def test_empty_funnel_renders_placeholder(self):
        empty_repo = Path(self._tmp.name) / "empty"
        data = t.build_data(empty_repo, LIFECYCLE,
                            {"strategies": []}, None, "test", TODAY)
        md = t.render_markdown(data, TODAY, "dry-run")
        self.assertIn("no TRL artifacts yet", md)
        self.assertIn("board unreachable", md)

    def test_metric_cell_formats(self):
        self.assertEqual(t._fmt_metric(None, "sharpe"), "—")
        self.assertEqual(t._fmt_metric({"value": 0.562, "path": "sharpe"},
                                       "sharpe"), "0.56")
        self.assertEqual(t._fmt_metric(
            {"value": 248.5, "path": "excess_vs_bench_pp"}, "excess"),
            "+248.5pp")
        self.assertEqual(t._fmt_metric({"value": 0.041, "path": "ic"},
                                       "ic"), "0.041")


if __name__ == "__main__":
    unittest.main()
