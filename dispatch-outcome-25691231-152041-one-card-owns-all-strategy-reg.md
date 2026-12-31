# Dispatch Outcome — trading-gods-wave3-registry (OPS-3818)

**Card:** `trading-gods-wave3-registry`  
**Branch:** `dispatch/25691231-152041-one-card-owns-all-strategy-reg`  
**Date:** 2026-12-31  

## What Changed / Found

Registered the initial wave-3 God candidates in `experiments/trading-strategy-eval/strategy-registry.json` (`updated: "2026-12-31"`), keeping `multiple_testing.trials.cumulative_scored_variants` unchanged at `1983` (+0 trials; no variants have been scored yet):

1. **`tfex-options-sentiment`** (`status: candidate`, `wave: 3`, `primary_horizon: H1-week-to-H1-month`, `data_ready_after: "2027-02-01"`): Put/call OI ratio + IV skew + front-month SET50 futures basis as a SET50 regime filter. Accumulating via `collect_tfex_options.py` (`tfex-options-collect`, chain snapshots since 2026-12-25/26, `s50_front_month.csv` 2025-06-27+); includes `plan` (`cadence: daily-close`, `gate_inputs`, `entry_text`, `exit_text`, `review_note`) for `strategies/declared.py`.
2. **`set-biglot-flow`** (`status: candidate`, `wave: 3`, `primary_horizon: H0-to-H1-week`, `data_ready_after: "2027-02-01"`): SET big-lot trade prints (`settrade_flow/biglot_*.jsonl` via `collect_settrade_flow.py`, forward-only since 2026-12-24) vs symbol returns on `set_pit_stocks_tr`; includes `plan` (`cadence: daily-close`) for `strategies/declared.py`.
3. **`set-short-interest`** (`status: candidate`, `wave: 3`, `primary_horizon: H1-week-to-H1-month`, `data_ready_after: "2027-01-18"`): `set_short_sales_daily.csv` (accumulating since 2026-12-18; 8 sessions through 2026-12-29) + `set_nvdr_stock_daily.csv` / `set_nvdr_outstanding.csv` (19 sessions 2026-11-30..2026-12-29) + `settrade_flow/shortsales_*.jsonl` squeeze/fade; includes `plan` (`cadence: daily-close`) for `strategies/declared.py`.
4. **`set-fundamental-value`** (`status: candidate`, `wave: 3`, `primary_horizon: H3-months`, `gated_on: "set50-filings-fundamentals-extract"`): Placeholder candidate for filing-date PIT valuation/quality on SET50, gated on `set50-filings-fundamentals-extract` (OPS-3813) merge; quarterly cadence placeholder with no daily declared `plan`.

Checked all four wave-3 eval cards (`pead-earnings-drift` OPS-3815, `set-news-sentiment-drift` OPS-3814, `gold-flow-composite` OPS-3816, `set-insider-selling-veto` OPS-3817) and `set50-filings-fundamentals-extract` (OPS-3813) on kanban and `origin/dispatch/*`: all remain in `column: backlog` with zero scorecard/eval artifacts produced yet, so item (5) is deferred until their eval cards produce artifacts.

## Result

- `experiments/trading-strategy-eval/strategy-registry.json` updated cleanly (43 strategies total: 16 candidate, 10 incubate-paper, 6 reject, 9 dead, 2 retire).
- `strategies/declared.py::plan_declared()` renders monitor-only passive daily plans for `tfex-options-sentiment`, `set-biglot-flow`, and `set-short-interest`.
- `scripts/trading/exploration-catalog.py --no-board --no-report --json` classifies all 4 new entries at Step 3 (`Hypothesis (Pre-Registered)`) in domain `set` with `warnings: 0`.
- `experiments/trading-strategy-eval/registry_milestones.py --today 2026-12-31` runs cleanly (`n_events: 0`).
- `scripts/report-daily-brief.py::trading_pulse()` reads the updated counts (`1,983 scored variants · 16 candidate / 10 incubate-paper`) with zero errors.
- `pytest tests/test_trendline_live_signal.py tests/test_trl_scoreboard.py tests/test_trl_stage.py tests/test_exploration_catalog.py tests/test_trl_sweep.py` passed (`82 passed`).

## How to Verify

```bash
python3 -c '
import json, sys
sys.path.insert(0, "experiments/trading-strategy-eval")
reg = json.load(open("experiments/trading-strategy-eval/strategy-registry.json"))
assert reg["multiple_testing"]["trials"]["cumulative_scored_variants"] == 1983
from strategies.declared import plan_declared
for sid in ("tfex-options-sentiment", "set-biglot-flow", "set-short-interest"):
    defn = next(s for s in reg["strategies"] if s["id"] == sid)
    assert plan_declared(defn, {}, {}, [])["conditioners"]["declared_cadence"] == "daily-close"
'
python3 scripts/trading/exploration-catalog.py --no-board --no-report --json | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["summary"]["warnings"]==0'
pytest tests/test_trendline_live_signal.py tests/test_trl_scoreboard.py tests/test_trl_stage.py tests/test_exploration_catalog.py tests/test_trl_sweep.py
```

```yaml
spec_coverage:
  - item: "(1) Register tfex-options-sentiment candidate (status: candidate, wave: 3, primary_horizon, edge_hypothesis, universe, data_ready_after)"
    status: done
    note: "Added to experiments/trading-strategy-eval/strategy-registry.json with data_ready_after=2027-02-01 and declared daily-close plan"
  - item: "(2) Register set-biglot-flow candidate (status: candidate, wave: 3, primary_horizon, edge_hypothesis, universe, data_ready_after)"
    status: done
    note: "Added to experiments/trading-strategy-eval/strategy-registry.json with data_ready_after=2027-02-01 and declared daily-close plan"
  - item: "(3) Register set-short-interest candidate (status: candidate, wave: 3, primary_horizon, edge_hypothesis, universe, data_ready_after)"
    status: done
    note: "Added to experiments/trading-strategy-eval/strategy-registry.json with data_ready_after=2027-01-18 and declared daily-close plan"
  - item: "(4) Register set-fundamental-value placeholder candidate gated on set50-filings-fundamentals-extract merge"
    status: done
    note: "Added to experiments/trading-strategy-eval/strategy-registry.json with gated_on=set50-filings-fundamentals-extract and H3-months horizon"
  - item: "(5) Register pead-earnings-drift, set-news-sentiment-drift, gold-flow-composite, set-insider-selling-veto as candidates once their eval cards produce artifacts"
    status: not-done
    note: "All 4 eval cards remain in kanban backlog with zero scorecard artifacts produced as of 2026-12-31; deferred until eval cards produce artifacts"
  - item: "Include plan:{cadence,gate_inputs} blocks where declared-rule daily plans apply (strategies/declared.py zero-Python path)"
    status: done
    note: "Added plan:{cadence,gate_inputs,entry_text,exit_text,review_note} to tfex-options-sentiment, set-biglot-flow, and set-short-interest; verified via plan_declared()"
  - item: "Bump cumulative trial counter only for actually-scored variants"
    status: done
    note: "No variants scored; multiple_testing.trials.cumulative_scored_variants remains 1983 (+0)"
```

lessons:
- scripts/trading/exploration-catalog.py treats any status=candidate entry with status_reason, evaluation, or decision populated as Step 4 (Experimentation) instead of Step 3 (Pre-Registered Hypothesis); keep pre-eval notes in execution_notes/blocker until first score.
- tfex/options/series/*.jsonl has ~2y rolling EOD OHLCV+OI, whereas IV and Greeks live only in daily forward chain.json snapshots starting 2026-12-26; IV-skew signals cannot backfill before 2026-12-26.
- Prior lab-set-pead-study (docs/reports/2026-12-18-set-pead-study.md) already tested close-of-t0 PEAD (NULL verdict) — the new pead-earnings-drift (OPS-3815) card has not produced artifacts yet.
