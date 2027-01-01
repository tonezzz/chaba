"""Unit tests for scripts/trading/exploration-catalog.py.

Synthetic tmp-repo fixture tests covering all 5 catalogs + ssot.jobs.yml
+ vi-rank-pilot-ledger.json + cross-catalog deduplication + drift checks
+ Markdown/JSON rendering + live-repo smoke test. Zero network access.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "exploration-catalog.py"

spec = importlib.util.spec_from_file_location("exploration_catalog", SCRIPT)
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)


def _write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _build_fixture_repo(root: Path) -> None:
    # 1. Minimal trading-lifecycle.yml
    _write_yaml(
        root / "docs" / "ssot" / "trading-lifecycle.yml",
        {
            "version": 1,
            "cost_model_versions": [
                {"id": "flat-15bps-side", "status": "screen-only"},
                {"id": "cost-model-v2", "status": "canonical"},
            ],
            "stages": [
                {"n": n, "id": sid, "name": sid.upper()}
                for n, sid in enumerate(
                    ["idea", "screen", "pit", "cost", "book", "stress", "verdict", "paper", "live"]
                )
            ],
        },
    )

    # 2. strategy-registry.json
    _write_json(
        root / "experiments" / "trading-strategy-eval" / "strategy-registry.json",
        {
            "schema_version": "strategy-registry/v1",
            "strategies": [
                {
                    "id": "sector-mom12",
                    "name": "SET Sector Momentum 12m",
                    "status": "incubate-paper",
                    "asset_class": "thai-equity-sectors",
                    "status_reason": "paper incubation",
                },
                {
                    "id": "stock-mom6",
                    "name": "Stock Momentum 6m",
                    "status": "dead",
                    "asset_class": "thai-equities",
                    "status_reason": "p-it-artifact",
                },
                {
                    "id": "unscored-cand",
                    "name": "Unscored Candidate",
                    "status": "candidate",
                    "asset_class": "thai-equities",
                },
                {
                    "id": "set-buyback-announcement",
                    "name": "SET Buyback Announcement",
                    "status": "candidate",
                    "asset_class": "thai-equities",
                },
                {
                    "id": "gated-cand",
                    "name": "Data-Gated Candidate",
                    "status": "candidate",
                    "asset_class": "thai-equities",
                    "data_ready_after": "2999-01-01",
                },
            ],
        },
    )

    # 3. TRL stage-7 artifact for sector-mom12
    _write_json(
        root / "docs" / "reports" / "trading-lifecycle" / "card-sector" / "stage-7.json",
        {
            "schema_version": "trl-stage-artifact/v1",
            "card": "card-sector",
            "strategy": "sector-mom12",
            "stage": 7,
            "verdict": "marginal",
            "metrics": {"paper_oos_days": 5},
            "reproduce_cmd": "echo ok",
            "data_snapshot": {"window": ["2026-12-14", "2026-12-20"], "sources": ["set"]},
            "cost_model_version": "cost-model-v2",
            "created": "2026-12-20",
        },
    )

    # 4. gold theories.json
    _write_json(
        root / "experiments" / "gold-thb-usd-causality" / "theories.json",
        {
            "theories": [
                {
                    "theory_id": "gold-paper-oos",
                    "status": "live",
                    "assets": ["XAU_THB_BG"],
                    "hypothesis": "Daily close paper ledger.",
                    "pre_registered": True,
                },
                {
                    "theory_id": "gold-shadow-v1",
                    "status": "shadow",
                    "assets": ["XAU_USD"],
                    "hypothesis": "Shadow test.",
                    "pre_registered": True,
                },
            ]
        },
    )

    # 5. vi-rank-pilot-ledger.json
    _write_json(
        root / "docs" / "reports" / "vi-rank-pilot-ledger.json",
        {
            "card": "vi-rank-pilot-300k",
            "created_at": "2026-12-20",
            "pilot_budget_thb": 300000,
            "holdings": [{"ticker": "AAA"}],
        },
    )

    # 6. idea-register.yml (includes cross-link sector-rotation -> sector-mom12 and past-due parked)
    _write_yaml(
        root / "docs" / "ssot" / "idea-register.yml",
        {
            "ideas": [
                {
                    "id": "sector-rotation",
                    "idea": "SET sector rotation",
                    "domain": "set",
                    "stage": "ledger",
                    "findings": [{"summary": "Paper active"}],
                },
                {
                    "id": "old-parked",
                    "idea": "Past due parked idea",
                    "domain": "macro",
                    "stage": "parked",
                    "revisit_after": "2026-01",
                },
                {
                    "id": "nb10-raw",
                    "idea": "Captured idea",
                    "domain": "set",
                    "stage": "captured",
                },
                {
                    "id": "screen-item",
                    "idea": "Active screen",
                    "domain": "set",
                    "stage": "screening",
                },
            ]
        },
    )

    # 7. event-taxonomy.yml
    _write_yaml(
        root / "docs" / "ssot" / "event-taxonomy.yml",
        {
            "classes": [
                {
                    "class": "buyback",
                    "label": "Share buyback",
                    "market": "th",
                    "status": "verdict",
                    "verdict": "PROMOTE",
                    "n_events": 106,
                },
                {
                    "class": "ma_announcement",
                    "label": "M&A announcement",
                    "market": "th",
                    "status": "verdict",
                    "verdict": "PROMOTE",
                    "n_events": 428,
                },
                {
                    "class": "exec_change",
                    "label": "Exec change",
                    "market": "th",
                    "status": "verdict",
                    "verdict": "NULL",
                    "n_events": 1402,
                },
                {
                    "class": "dividend_declaration",
                    "label": "Dividend",
                    "market": "th",
                    "status": "verdict",
                    "verdict": "MONITOR",
                    "n_events": 7000,
                },
                {
                    "class": "macro_cpi_gdp",
                    "label": "CPI/GDP",
                    "market": "multi",
                    "status": "untested",
                    "verdict": "n/a",
                    "n_events": 0,
                },
            ]
        },
    )

    # 8. ssot.jobs.yml (includes one mapped job and one uncataloged paper job)
    _write_yaml(
        root / "docs" / "ssot" / "infrastructure" / "ssot.jobs.yml",
        {
            "jobs": [
                {"id": "set-sector-paper", "host": "tony_dell"},
                {"id": "buyback-watch", "host": "tony_dell"},
                {"id": "set-factor-paper", "host": "tony_dell"},
                {"id": "set-mystery-paper", "host": "tony_dell"},
            ]
        },
    )


class TestExplorationCatalogFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        _build_fixture_repo(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cross_catalog_deduplication_and_step_classification(self) -> None:
        data = ec.build_catalog(
            self.repo,
            today=date(2026, 12, 25),
            cards=[
                {"id": "trading-meta-policy-chess-layer", "column": "backlog", "title": "Meta policy"},
                {"id": "set-untracked-alpha-idea", "column": "doing", "title": "Untracked alpha"},
            ],
            board_source="board-api",
        )
        by_id = {e["id"]: e for e in data["entries"]}

        # sector-mom12 merged strategy-registry + idea-register:sector-rotation + trl + job
        sec = by_id["sector-mom12"]
        self.assertEqual(sec["scientific_step"], 6)
        self.assertTrue(sec["trl_artifact_verified"])
        self.assertEqual(sec["trl_stage"], 7)
        self.assertIn("strategy-registry", sec["sources"])
        self.assertIn("idea-register", sec["sources"])
        self.assertIn("trl", sec["sources"])
        self.assertIn("set-sector-paper", sec["jobs"])
        self.assertNotIn("sector-rotation", by_id)

        # Spot-check each step
        self.assertEqual(by_id["gold-paper-oos"]["scientific_step"], 7)
        self.assertEqual(by_id["vi-rank-pilot-300k"]["scientific_step"], 7)
        self.assertEqual(by_id["gold-shadow-v1"]["scientific_step"], 6)
        self.assertEqual(by_id["set-buyback-announcement"]["scientific_step"], 5)
        self.assertIn("strategy-registry", by_id["set-buyback-announcement"]["sources"])
        self.assertIn("event-taxonomy", by_id["set-buyback-announcement"]["sources"])
        self.assertIn("buyback-watch", by_id["set-buyback-announcement"]["jobs"])
        self.assertNotIn("buyback", by_id)
        self.assertEqual(by_id["screen-item"]["scientific_step"], 4)
        self.assertEqual(by_id["unscored-cand"]["scientific_step"], 3)
        # OPS-3819: data_ready_after in the future gates the candidate
        # back to speculation until its accumulation window closes.
        self.assertEqual(by_id["gated-cand"]["scientific_step"], 2)
        self.assertIn("Data gate", by_id["gated-cand"]["next_action"])
        self.assertEqual(by_id["gated-cand"]["data_ready_after"],
                         "2999-01-01")
        self.assertEqual(by_id["dividend_declaration"]["scientific_step"], 2)
        self.assertEqual(by_id["trading-meta-policy-chess-layer"]["scientific_step"], 2)
        self.assertEqual(by_id["nb10-raw"]["scientific_step"], 1)
        self.assertEqual(by_id["macro_cpi_gdp"]["scientific_step"], 1)
        self.assertEqual(by_id["stock-mom6"]["scientific_step"], 0)
        self.assertEqual(by_id["exec_change"]["scientific_step"], 0)

    def test_drift_detectors(self) -> None:
        data = ec.build_catalog(
            self.repo,
            today=date(2026, 12, 25),
            cards=[{"id": "trading-new-untracked-card", "column": "doing", "title": "New trading card"}],
            board_source="board-api",
        )
        drift = data["drift"]
        self.assertIn("set-mystery-paper", drift["uncataloged_paper_jobs"])
        self.assertNotIn("set-sector-paper", drift["uncataloged_paper_jobs"])
        self.assertNotIn("set-factor-paper", drift["uncataloged_paper_jobs"])
        self.assertNotIn("buyback-watch", drift["uncataloged_paper_jobs"])
        self.assertEqual(drift["registry_missing_trl"],
                         ["gated-cand", "set-buyback-announcement",
                          "unscored-cand"])
        self.assertEqual(drift["event_promote_not_in_trl"], ["ma_announcement"])
        self.assertEqual([x["id"] for x in drift["parked_past_due"]], ["old-parked"])
        self.assertEqual([x["id"] for x in drift["uncataloged_active_cards"]], ["trading-new-untracked-card"])

    def test_markdown_rendering_contains_all_sections(self) -> None:
        data = ec.build_catalog(self.repo, today=date(2026, 12, 25), cards=None, board_source="disabled")
        md = ec.render_markdown(data)
        self.assertIn("# Trading Exploration Catalog — 2026-12-25", md)
        self.assertIn("## Live Forward-OOS Scoreboard (Step 6 & 7)", md)
        self.assertIn("## Catalog Drift & Hygiene Checks", md)
        for step_n in ec.STEP_ORDER:
            self.assertIn(ec.STEP_LABELS[step_n], md)

    def test_live_oos_scoreboard_fixture_and_missing_dirs(self) -> None:
        # Missing dirs silently skip
        data_empty = ec.build_catalog(
            self.repo,
            today=date(2026, 12, 29),
            set_paper_dir=self.repo / "does-not-exist-set",
            gold_paper_dir=self.repo / "does-not-exist-gold",
        )
        # Still picks up vi-rank-pilot-ledger.json inside fixture repo
        ids_empty = [r["id"] for r in data_empty["live_oos_scoreboard"]]
        self.assertEqual(ids_empty, ["vi-rank-pilot-300k"])

        set_dir = self.repo / "set_paper"
        gold_dir = self.repo / "gold_paper"
        _write_json(
            set_dir / "summary_oos_buyback.json",
            {
                "window": ["2026-12-28", "2026-12-29"],
                "total_ret_pct": 1.25,
                "bench_ret_pct": 0.5,
                "excess_pp": 0.75,
                "maxdd_pct": -0.4,
                "n_trades_taken": 2,
                "n_days": 2,
            },
        )
        _write_json(
            gold_dir / "summary_oos.json",
            {
                "window": ["2026-11-02", "2026-12-28"],
                "total_pnl_thb": -1200.0,
                "final_mtm_thb": 300.0,
                "buyhold_xau_thb_bg_ret": -4.5,
                "n_trades": 2,
                "final_pos": "LONG",
            },
        )
        data = ec.build_catalog(
            self.repo,
            today=date(2026, 12, 29),
            set_paper_dir=set_dir,
            gold_paper_dir=gold_dir,
        )
        sb = {r["id"]: r for r in data["live_oos_scoreboard"]}
        self.assertEqual(sb["set-buyback-announcement"]["excess"], "+0.75pp")
        self.assertEqual(sb["gold-paper-oos"]["bench_ret"], "-4.50%")
        self.assertIn("LONG", sb["gold-paper-oos"]["kill_status"])
        md = ec.render_markdown(data)
        self.assertIn("`set-buyback-announcement`", md)
        self.assertIn("`gold-paper-oos`", md)
        by_id = {e["id"]: e for e in data["entries"]}
        self.assertEqual(by_id["set-buyback-announcement"]["live_oos"]["excess"], "+0.75pp")
        self.assertEqual(by_id["gold-paper-oos"]["live_oos"]["family"], "Gold")


class TestExplorationCatalogLiveRepoSmoke(unittest.TestCase):
    def test_live_repo_smoke(self) -> None:
        data = ec.build_catalog(REPO, today=date(2026, 12, 25), cards=None, board_source="disabled")
        s = data["summary"]
        self.assertGreater(s["total_entries"], 50)
        self.assertGreater(s["active_entries"], 20)
        self.assertGreater(s["graveyard_entries"], 15)
        self.assertEqual(s["warnings"], 0, f"Unexpected warnings: {data['warnings']}")
        # All active steps populated on real repo
        for step_key in ("7", "6", "5", "4", "2", "1", "0"):
            self.assertGreater(s["by_step"].get(step_key, 0), 0, f"Empty step {step_key}")


if __name__ == "__main__":
    unittest.main()
