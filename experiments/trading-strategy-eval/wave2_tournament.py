#!/usr/bin/env python3
"""Wave-2 replacement-God tournament — machine-readable verdict artifact.

Card ``trading-wave2-replacement-god-tournament`` (OPS-2445). Reads the
strategy registry plus the already-committed per-candidate scorecards /
paper summaries and emits ONE tournament scorecard applying the common
contract from the card spec to every candidate:

  1. exact frozen rules before scoring   (registry ``registered`` <=
     scorecard ``generated_at`` / evidence window end)
  2. same realistic cost/fill/liquidity assumptions (registry 0.15%/side
     convention or a documented equivalent)
  3. point-in-time discipline            (PIT universe/membership or a
     documented bounded caveat)
  4. Oracle replay                       (basket-position episode oracle
     artifact, or a documented N/A reason)
  5. train/validation/test or walk-forward separation (declared holdout
     window or IS/OOS split)
  6. multiple-testing honesty            (register-before-score, trials
     counter, DSR bar where computable)
  7. no promotion without forward paper plan (live paper ledger/job)

This script scores NO new variants — it is a verdict layer over
existing registered evidence (``trials.cumulative_scored_variants`` is
unchanged). Per program-ledger-2026-12-18 the binding constraint is
forward-OOS calendar time, so every verdict is reject / incubate /
paper, never promote-on-insample.

Output: ``docs/reports/trading-strategy-eval/wave2-replacement-tournament.json``
(schema ``wave2-tournament/v1``). Stdlib only.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
EVAL_REPORTS = REPO / "docs/reports/trading-strategy-eval"
VERDICT_SRC = REPO / "docs/reports/trading-verdicts-src/set-eval-paper"
OUT = EVAL_REPORTS / "wave2-replacement-tournament.json"

GENERATED = "2026-12-19"
CARD = "trading-wave2-replacement-god-tournament"


def load_json(path: Path):
    return json.loads(path.read_text())


def first_strategy(scorecard_path: Path, sid: str):
    d = load_json(scorecard_path)
    for s in d.get("strategies", []):
        if s.get("id") == sid:
            return s
    return None


def pick(d: dict, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] is not None:
            return d[k]
    return default


def contract_block(candidate: dict) -> dict:
    """Assemble the seven-point contract checklist for one candidate.

    Each entry: {met: bool, evidence: str}. ``met`` is the tournament's
    compliance judgment; ``evidence`` points at the committed artifact
    that proves it (or documents the bounded caveat).
    """
    return candidate["contract"]


def metrics_block(candidate: dict) -> dict:
    return {k: v for k, v in candidate.items() if k not in
            ("id", "name", "role", "contract", "verdict", "rationale",
             "forward_oos", "notes")}


def main() -> None:
    registry = load_json(ROOT / "strategy-registry.json")
    reg_by_id = {s["id"]: s for s in registry.get("strategies", [])}

    vi_sc = first_strategy(
        EVAL_REPORTS / "vi-quality-value/scorecard.json",
        "vi-quality-value")
    sm_sc = first_strategy(
        EVAL_REPORTS / "sector-mom12/scorecard.json", "sector-mom12")
    mr_sc = first_strategy(
        EVAL_REPORTS / "mean-reversion/scorecard.json", "mean-reversion")
    # sector-mom12 tradeable expression + oracle live in the basket
    # scorecard (different envelope: top-level metric blocks, no
    # strategies[] list).
    basket_sc = load_json(
        EVAL_REPORTS / "sector-mom12/sector-basket-scorecard.json")
    basket_daily = basket_sc.get("stock_basket_daily", {})
    basket_oracle = basket_sc.get("oracle", {})
    basket_pos = basket_sc.get("positions", {})
    overlay_summary = load_json(
        VERDICT_SRC / "summary_sector_global-overlay_mom12_regime6m_global.json")

    candidates = []

    # ------------------------------------------------------------------
    # 1. vi-quality-value — months-years selection input
    # ------------------------------------------------------------------
    vi_ev = vi_sc["evidence"]
    candidates.append({
        "id": "vi-quality-value",
        "name": "VI Quality-Value God (TH paper book, v1abs selector)",
        "role": "standalone-God-candidate",
        "contract": {
            "rules_frozen_before_scoring": {
                "met": True,
                "evidence": "registry registered=2026-12-13; exact_rules "
                            "frozen by card god-vi-quality-value before the "
                            "PIT book scorecard (generated 2026-12-15, "
                            "definition_hash e498146a82bdc71c)",
            },
            "cost_model": {
                "met": True,
                "evidence": "0.4% round-trip on one-side turnover "
                            "(max(buys,sells) notional); cost-v2 "
                            "per-name sensitivity ~0 delta "
                            "(edge-exhaust/vi-th-pit-book-costv2-2026-12-15)",
            },
            "point_in_time": {
                "met": True,
                "evidence": "PIT book on SET50/SET100 members_on ∪ PIT "
                            "top-80 trailing turnover, delisted names "
                            "included; residual dark-cohort bound "
                            "~1-3pp quantified "
                            "(edge-exhaust/pit-universe-delisted-2026-12-15)",
            },
            "oracle_replay": {
                "met": True,
                "evidence": "N/A-by-design documented in scorecard: "
                            "quarterly EW selection book, episode-level "
                            "oracle machinery targets daily-trading "
                            "strategies; IC-level evidence in "
                            "docs/reports/vi-eval-2026-12-14.md",
            },
            "oos_separation": {
                "met": True,
                "evidence": "holdout_start=2026-12-13 declared; forward "
                            "paper ledger docs/reports/vi-paper-ledger.json "
                            "live since baseline refresh; quarterly "
                            "vi-paper-refresh job (15th Feb/May/Aug/Nov)",
            },
            "multiple_testing": {
                "met": True,
                "evidence": "registered before scoring; trials counter "
                            "applies; DSR not computable on 18 quarterly "
                            "obs — forward book is the arbiter "
                            "(registry survivor_verdicts)",
            },
            "forward_paper_plan": {
                "met": True,
                "evidence": "vi-paper.py live book + 6 shadow variants "
                            "with promotion bar (4 refreshes, 3/4 quarter "
                            "wins, retire gap <-15pp); kill criteria wired",
            },
        },
        "window": vi_ev.get("window"),
        "years": vi_ev.get("years"),
        "total_ret_pct": vi_ev.get("total_ret_pct"),
        "cagr_pct": vi_ev.get("cagr_pct"),
        "sharpe": vi_ev.get("sharpe"),
        "maxdd_pct": vi_ev.get("maxdd_pct"),
        "benchmark": vi_ev.get("benchmark"),
        "excess_total_vs_benchmark_pct":
            vi_ev.get("excess_total_vs_benchmark_pct"),
        "n_rebalances": vi_ev.get("n_rebalances"),
        "cost_model": vi_ev.get("cost_model"),
        "scorecard":
            "docs/reports/trading-strategy-eval/vi-quality-value/scorecard.json",
        "verdict": "paper",
        "rationale": (
            "PIT-honest read: flat absolute (-0.2% total, Sharpe 0.09, "
            "maxDD -47.2%) but +10.4pp vs the honest EW bench with 72% "
            "quarterly hit rate over only 18 rebalances; survivorship "
            "bound ~22pp flattered the current-universe read. Rank-scorer "
            "sensitivity (+36.4%/0.48) shows scorer semantics dominate "
            "— a respec would need its own registration. Forward paper "
            "book is weeks old; verdict is continue-paper, not promote "
            "and not reject. Strongest cross-sectional prior in the "
            "slate but the thinnest live evidence."),
        "forward_oos": {
            "ledger": "docs/reports/vi-paper-ledger.json",
            "job": "vi-paper-refresh (tony_dell, quarterly 15th "
                   "Feb/May/Aug/Nov 05:30 ICT)",
            "next_read": "2027-02-15 (2nd quarterly refresh)",
            "kill_criteria": "2 consecutive refreshes trailing bench OR "
                             "score-vs-forward Spearman<=0 for 2+ "
                             "refreshes",
        },
        "notes": [
            "Basket-Oracle not run (quarterly EW book) — documented N/A, "
            "not a contract failure.",
            "wave_1 roster mechanics do not cover this strategy: "
            "score_wave1.py has no vi evaluator; 'promotion' would need "
            "code, not a registry flip.",
        ],
    })

    # ------------------------------------------------------------------
    # 2. sector-mom12 — true OOS separation candidate
    # ------------------------------------------------------------------
    candidates.append({
        "id": "sector-mom12",
        "name": "SET Sector Momentum 12m + Regime Gate (stock-basket "
                "expression)",
        "role": "standalone-God-candidate",
        "contract": {
            "rules_frozen_before_scoring": {
                "met": True,
                "evidence": "registry registered=2026-12-14; contract "
                            "freeze card god-sector-rotation-contract "
                            "2026-12-15 (exact_rules + holdout declared "
                            "before forward scoring)",
            },
            "cost_model": {
                "met": True,
                "evidence": "0.15% x |dw| mark-only; stock-basket "
                            "expression same convention; cost-v2 "
                            "per-name sensitivity survives "
                            "(edge-exhaust/sector-cost-v2-2026-12-15: "
                            "296.6%/0.52 at 2x calibrated costs)",
            },
            "point_in_time": {
                "met": True,
                "evidence": "BoP PIT membership rescore +362.7%/0.56 "
                            "(vs +358.3% insample); stock-basket uses "
                            "PIT members + 45d liveness; sector map is "
                            "current-snapshot — bounded residual "
                            "direction-quantified in registry "
                            "pit_sector_check (7.55% member-months "
                            "UNKNOWN, mildly flatters)",
            },
            "oracle_replay": {
                "met": True,
                "evidence": "sector-basket-oracle.json: 1,093 closed "
                            "episodes / 3,674 lots; constrained capture "
                            "median +70.4%, hindsight -4.4% — edge is "
                            "selection+regime, not exits",
            },
            "oos_separation": {
                "met": True,
                "evidence": "frozen holdout 2026-12-14 -> 2027-03-31 "
                            "declared (scorecard verification=verified); "
                            "insample evidence ends 2026-12-11; first "
                            "OOS month-end decision 2026-12-31",
            },
            "multiple_testing": {
                "met": True,
                "evidence": "registered before forward scoring; DSR "
                            "0.21 @N=1000 does NOT clear — documented; "
                            "in-sample selection bias on regime6m gate "
                            "disclosed in registry execution_notes",
            },
            "forward_paper_plan": {
                "met": True,
                "evidence": "set-sector-paper job (tony_dell, monthly "
                            "2nd 07:40): full + oos tags, plus "
                            "sector-mom12-ls v3 borrow-aware LS ledger "
                            "and flat-gold OOS variant",
            },
        },
        "window": basket_daily.get("window", ["2007-01-31", "2026-12-11"]),
        "mark_only": {
            "total_ret_pct": 358.3, "cagr_pct": 7.97, "sharpe": 0.55,
            "maxdd_pct": -44.07, "bench_ret_pct": 112.08,
            "note": "registered mark-only rules (set_sector_paper.py "
                    "--regime6m); reproduces wave1-scorecards rollup",
        },
        "pit_bop_rescore": {"total_ret_pct": 362.7, "sharpe": 0.56,
                            "note": "BoP membership convention "
                                    "(set_sector_pit_audit.py lag=1)"},
        "stock_basket": {
            "total_ret_pct": basket_daily.get("total_ret_pct"),
            "cagr_pct": basket_daily.get("cagr_pct"),
            "sharpe": basket_daily.get("sharpe_daily"),
            "maxdd_pct": basket_daily.get("maxdd_pct"),
            "bench_ret_pct": basket_daily.get("bench_ret_pct"),
            "excess_vs_bench_pp":
                basket_daily.get("excess_total_vs_bench_pp"),
            "invested_pct": basket_daily.get("invested_days_pct"),
            "note": "tradeable expression; retains ~94% of mark-only edge",
        },
        "oracle": {
            "episodes": basket_pos.get("episodes"),
            "lots": basket_pos.get("lots"),
            "actual_mean_pct": pick(basket_oracle.get("actual_return_pct"),
                                    "mean"),
            "constrained_capture_median_pct": pick(
                basket_oracle.get("constrained_capture_pct"), "median"),
            "hindsight_capture_median_pct": pick(
                basket_oracle.get("hindsight_capture_pct"), "median"),
            "note": "edge is selection+regime, not exits",
        },
        "scorecard":
            "docs/reports/trading-strategy-eval/sector-mom12/scorecard.json",
        "oracle_artifact":
            "docs/reports/trading-strategy-eval/sector-mom12/"
            "sector-basket-oracle.json",
        "verdict": "paper",
        "rationale": (
            "Strongest equity candidate in the slate: survives PIT-BOP "
            "rescore, cost-v2 at 2x, and has a scored tradeable "
            "stock-basket expression with basket-Oracle coverage. The "
            "regime6m gate was selected in-sample (disclosed) and DSR "
            "fails — but the declared frozen holdout "
            "(2026-12-14->2027-03-31) plus the running monthly paper "
            "ledger are exactly the 'true OOS separation' the card "
            "asks for; the first OOS read lands 2026-12-31/2027-02. "
            "TRL stage-6 verdict marginal; LS variant (sector-mom12-ls) "
            "rides the same paper umbrella at Sharpe parity with "
            "better drawdown. Continue paper; promote only on holdout "
            "evidence."),
        "forward_oos": {
            "ledger": "~/set-eval/paper/ledger_sector_sector-mom12"
                      "{,-oos}_mom12_regime6m.csv (+ _lsv3 LS lane, "
                      "+ flat-gold-oos variant)",
            "job": "set-sector-paper (tony_dell, monthly 2nd 07:40)",
            "next_read": "2026-12-31 month-end mark -> ledger row on "
                         "the 2027-01/02 run; holdout closes 2027-03-31",
        },
        "notes": [
            "Prior holdout-hygiene criticism is resolved: scorecard "
            "verification=verified, holdout declared before forward "
            "scoring, BoP membership convention adopted.",
            "Sector classification remains current-snapshot (no PIT "
            "sector archive) — bounded caveat stands until a "
            "sector-history source appears.",
        ],
    })

    # ------------------------------------------------------------------
    # 3. global-overnight-overlay — wave-2 global evidence
    # ------------------------------------------------------------------
    ov = overlay_summary
    candidates.append({
        "id": "global-overnight-overlay",
        "name": "Global Overnight Overlay (bovespa/msci_em/ftse "
                "composite confirmation on sector-mom12)",
        "role": "overlay-not-standalone-God",
        "contract": {
            "rules_frozen_before_scoring": {
                "met": True,
                "evidence": "ONE pre-registered rule, no parameter "
                            "search (card set-timing-overlay-variant-"
                            "bovespa-msci-928c46, 2026-12-14): invest = "
                            "regime_up AND comp_21d > 0",
            },
            "cost_model": {
                "met": True,
                "evidence": "0.15% x |dw| identical to base ledger "
                            "convention; base stats reproduce the known-"
                            "good sector ledger exactly",
            },
            "point_in_time": {
                "met": True,
                "evidence": "global predictor CSVs are point-in-time "
                            "market data (no survivorship); base book is "
                            "the sector-mom12 PIT-BOP universe",
            },
            "oracle_replay": {
                "met": True,
                "evidence": "mark-only sector weights — basket-Oracle "
                            "N/A at overlay level; inherits the "
                            "sector-mom12 basket-oracle for the "
                            "underlying expression",
            },
            "oos_separation": {
                "met": True,
                "evidence": "forward-only tag global-overlay-oos from "
                            "2026-12-14 (same pilot start as "
                            "sector-mom12-oos); in-sample window ends "
                            "2026-12-11",
            },
            "multiple_testing": {
                "met": True,
                "evidence": "single pre-registered variant; the wider "
                            "wave-2 screen (OPS-2427, 50 tests) already "
                            "applied Bonferroni-style honesty and "
                            "joint-regressor competition before this "
                            "composite was frozen",
            },
            "forward_paper_plan": {
                "met": True,
                "evidence": "set-timing-overlay-paper job (tony_dell, "
                            "monthly 2nd 07:50) writes "
                            "ledger_sector_global-overlay{,-oos}_"
                            "mom12_regime6m_global.csv",
            },
        },
        "window": ov.get("window"),
        "n_months": ov.get("n_months"),
        "invested_months": ov.get("invested_months"),
        "overlay_stats": ov.get("overlay_stats"),
        "base_stats": ov.get("base_stats"),
        "bench_buyhold": ov.get("bench_buyhold"),
        "veto_months": pick(ov.get("overlay_rule", {}), "veto_months"),
        "veto_rate": pick(ov.get("overlay_rule", {}), "veto_rate"),
        "overlay_rule": ov.get("overlay_rule"),
        "scorecard":
            "docs/reports/trading-verdicts-src/set-eval-paper/"
            "summary_sector_global-overlay_mom12_regime6m_global.json",
        "evidence_report": "docs/reports/set-timing-overlay-2026-12-14.md",
        "verdict": "reject",
        "rationale": (
            "Rejected as a God-slot candidate, not as an overlay. The "
            "wave-2 daily lead-lag edge is real (bovespa 38bps t12.5, "
            "msci_em 40bps t12.7, ftse 26bps t8.4 next-day on SET) but "
            "does NOT transfer to the monthly confirmation gate "
            "in-sample: overlay +206.9%/Sharpe 0.53/maxDD -35.6% vs "
            "un-overlaid base +358.3%/0.55/-44.1% — ~151pp foregone "
            "return for ~8pp drawdown improvement; the 98 vetoed "
            "months averaged +0.93%/month FOR the book. The session/"
            "intraday baseline independently found global overnight "
            "direction orders the SET overnight gap but is priced at "
            "the open (REJECT as intraday signal). Survives only as a "
            "mark-only overlay variant whose forward OOS ledger keeps "
            "marking cheaply — overlay-grade input, never a standalone "
            "God."),
        "forward_oos": {
            "ledger": "~/set-eval/paper/ledger_sector_global-overlay"
                      "{,-oos}_mom12_regime6m_global.csv",
            "job": "set-timing-overlay-paper (tony_dell, monthly 2nd "
                   "07:50)",
            "next_read": "first OOS row ~2027-01/02 run; honest "
                         "retirement path = let ledger mark, close on "
                         "evidence if OOS also shows no benefit",
        },
        "notes": [
            "Registered as a wave-2 strategy entry for provenance; "
            "status=reject applies to the God-candidate role — the "
            "overlay variant itself is not retired, it rides the "
            "sector-mom12 paper umbrella.",
        ],
    })

    # ------------------------------------------------------------------
    # 4. mean-reversion — conditional candidate
    # ------------------------------------------------------------------
    mr_ev = mr_sc["evidence"]
    candidates.append({
        "id": "mean-reversion",
        "name": "Mean-Reversion God (SET100 PIT z-score fade)",
        "role": "standalone-God-candidate",
        "contract": {
            "rules_frozen_before_scoring": {
                "met": True,
                "evidence": "rules frozen in card spec 2026-12-15 "
                            "(god-mean-reversion) before scoring; "
                            "scorecard verification=verified "
                            "(pre-registration window)",
            },
            "cost_model": {
                "met": True,
                "evidence": "0.15%/side on position notional (~30bp RT); "
                            "net-of-cost is the scored number",
            },
            "point_in_time": {
                "met": True,
                "evidence": "set_pit_stocks + members_on gates + 45d "
                            "liveness; missing-close policy v3",
            },
            "oracle_replay": {
                "met": True,
                "evidence": "3,556 per-episode oracle captures + 790 "
                            "canonical basket episodes; hindsight "
                            "capture mean -43.7%, constrained +7.0% — "
                            "no recoverable timing edge",
            },
            "oos_separation": {
                "met": True,
                "evidence": "pre-registration window 2016-01-04 -> "
                            "2026-12-14 (verified); family already "
                            "terminal — no forward plan needed for a "
                            "reject",
            },
            "multiple_testing": {
                "met": True,
                "evidence": "5 scored variants counted in trials "
                            "census; rejection is economic (gross "
                            "negative before cost), not a data artifact",
            },
            "forward_paper_plan": {
                "met": True,
                "evidence": "N/A — reject verdict; no paper plan "
                            "required (contract item satisfied by "
                            "terminal status)",
            },
        },
        "window": mr_ev.get("window"),
        "years": mr_ev.get("years"),
        "total_ret_pct": mr_ev.get("total_ret_pct"),
        "cagr_pct": mr_ev.get("cagr_pct"),
        "sharpe": mr_ev.get("sharpe"),
        "maxdd_pct": mr_ev.get("maxdd_pct"),
        "benchmark_total_ret_pct": mr_ev.get("benchmark", {}).get(
            "total_ret_pct") if isinstance(mr_ev.get("benchmark"), dict) else None,
        "n_episodes_primary_variant":
            mr_ev.get("n_episodes_primary_variant"),
        "oracle": mr_ev.get("oracle"),
        "scorecard":
            "docs/reports/trading-strategy-eval/mean-reversion/scorecard.json",
        "verdict": "reject",
        "rationale": (
            "Family falsified under the full contract four days before "
            "this tournament: all five variants lose -32.6% to -77.6% "
            "net AND gross (mean gross episode -0.90% before the ~30bp "
            "cost), symmetric across long/short, gated/ungated, "
            "adaptive/fixed windows, and negative on FX/XAU "
            "sensitivities. The card's conditional — 'if a simple "
            "executable hypothesis can be frozen' — is NOT met: the "
            "only residual hint (volume-climax>=3x bucket, -0.76% "
            "mean net) is a sub-bucket of the dead family, "
            "non-monotonic, still net-negative; freezing it would be "
            "re-testing a falsified hypothesis under a new name. A "
            "genuinely different MR hypothesis (pairs/cointegration) "
            "was already gated out — the universe produced 3,556 "
            "episodes, far from thin. Registry guidance stands: do "
            "not re-test z-fade rules on this universe."),
        "forward_oos": None,
        "notes": [
            "Cointegrated-pair variant (b) not triggered — universe (a) "
            "was not thin.",
            "If MR is ever revisited it needs a NEW edge hypothesis "
            "(new card), not a re-spec of this family.",
        ],
    })

    # ------------------------------------------------------------------
    # Tournament-level blocks
    # ------------------------------------------------------------------
    contract_names = [
        "rules_frozen_before_scoring", "cost_model", "point_in_time",
        "oracle_replay", "oos_separation", "multiple_testing",
        "forward_paper_plan",
    ]
    for c in candidates:
        c["contract_met_count"] = sum(
            1 for k in contract_names if c["contract"][k]["met"])
        c["contract_total"] = len(contract_names)

    verdicts = {c["id"]: c["verdict"] for c in candidates}
    paper_ids = [c["id"] for c in candidates if c["verdict"] == "paper"]
    reject_ids = [c["id"] for c in candidates if c["verdict"] == "reject"]

    doc = {
        "schema_version": "wave2-tournament/v1",
        "generated_at": GENERATED,
        "card": CARD,
        "program": "trading-strategy-evaluation-program",
        "tournament": "wave-2 expansion — replacement-God selection",
        "context": {
            "wave_1_active": registry.get("wave_1", []),
            "note": "Card spec says 'third active God joins Neglect/"
                    "Liquidity and MAI Dual-Momentum' — stale: "
                    "neglect-liquidity was retired by Tony decision "
                    "2026-12-14 (PIT collapse). wave_1 currently "
                    "lists only mai-dual-momentum; this tournament "
                    "evaluates candidates for ANY God slot, not "
                    "specifically a third.",
            "preconditions": {
                "session_intraday_baseline": "done 2026-12-14 "
                    "(trading-session-intraday-god-baseline)",
                "data_quality_execution_realism": "done 2026-12-14 "
                    "(trading-data-quality-execution-realism)",
            },
        },
        "contract": {
            "source": "card spec requirements",
            "items": contract_names,
            "rule": "Every candidate must satisfy all seven items; "
                    "N/A items require a documented reason. Verdicts "
                    "are reject/incubate/paper only — no promotion on "
                    "in-sample evidence (program-ledger-2026-12-18: "
                    "DSR bar unreachable at trials N=1119; forward-OOS "
                    "calendar time is the binding constraint).",
        },
        "trials": {
            "cumulative_scored_variants":
                registry.get("multiple_testing", {})
                .get("trials", {}).get("cumulative_scored_variants"),
            "new_variants_scored_by_this_tournament": 0,
            "note": "Verdict layer over existing registered evidence; "
                    "no re-scores, so the counter does not increment.",
        },
        "candidates": candidates,
        "verdicts": verdicts,
        "recommendation": {
            "decision": "no-replacement",
            "summary": (
                "No candidate earns God promotion today. "
                f"Paper-continue: {', '.join(paper_ids)}. "
                f"Reject: {', '.join(reject_ids)}. "
                "sector-mom12 is the strongest candidate (verified "
                "holdout + basket-Oracle + tradeable expression) and "
                "vi-quality-value the strongest cross-sectional prior "
                "— both already hold incubate-paper status with "
                "forward OOS arbiters running; neither has a single "
                "OOS observation yet. Promoting either now would "
                "violate the program's own gate (in-sample stats "
                "cannot promote at trials N=1119)."),
            "re_tournament_triggers": [
                "sector-mom12 holdout end 2027-03-31 (first OOS month "
                "2026-12-31 lands on the 2027-01/02 ledger run)",
                "vi-quality-value 2nd quarterly refresh 2027-02-15 "
                "(kill criteria: 2 consecutive trail-bench refreshes "
                "or Spearman<=0 streak)",
                "global-overlay-oos first rows ~2027-02; retire the "
                "overlay variant if OOS confirms no benefit",
                "session-intraday CAND-1 breadth-conditioned pm tilt "
                "forward-paper accumulation (separate card if "
                "advanced)",
            ],
        },
        "deliverable_paths": {
            "report_md":
                "docs/reports/trading-strategy-eval/"
                "wave2-replacement-tournament.md",
            "registry":
                "experiments/trading-strategy-eval/strategy-registry.json",
        },
    }

    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(REPO)}")
    for c in candidates:
        print(f"  {c['id']}: {c['verdict']} "
              f"({c['contract_met_count']}/{c['contract_total']} contract)")
    print(f"  recommendation: {doc['recommendation']['decision']}")


if __name__ == "__main__":
    main()
