# Dispatch outcome — trading-trendline-god-family PHASE 0 (freeze semantics)

Card: `trading-trendline-god-family` (OPS-2660) · Branch:
`dispatch/20261219-153330-phase-0-freeze-semantics-befor` · Commit:
`6dca6a432c8` (not pushed, per dispatch rails)

## What changed

Phase-0 scope honored: **semantics frozen BEFORE any scoring — zero
variants scored, trials counter unchanged at 1119.**

- `experiments/trading-strategy-eval/strategy-registry.json` — 4 new
  wave-2 `status:candidate` entries (strategies 17 → 21), all
  `registered: 2026-12-19`:
  - `trend-donchian` (T1): close-based Donchian, N∈{55,120} ×
    exit∈{low-10, low-20, atr-trail-3} = 6 cells × 4 expressions
    (idx-set50/idx-set100/idx-mai/basket-ew) = **24 canonical cells**
  - `trend-donchian-index` (T4): index-only alias of T1, shares the 18
    index cells (**+0** trials dedup) so index evidence can promote
    independently
  - `trend-regression-channel` (T2): trailing-L OLS channel,
    L∈{20,60} × 4 expressions = **8 canonical cells**
  - `trend-pivot-trendline` (T3): canonical phase-2 definition frozen
    (5-bar fractal pivots, 2-pivot anchor, break entry, pivot-low
    exit) with explicit `phase_gate` — **0 scored until T1/T2 show
    life**
  - `multiple_testing.trials.pending_pre_registrations` records the
    expected increments: **+32 canonical** (1119→1151), **+32
    declared sensitivities** (decile cohort +8, pre-2016 index window
    +24), worst case +64; T4 +0, T3 0.
- `docs/reports/trading-strategy-eval/trendline-god-family-phase0-2026-12-19.md`
  — freeze record: candidate table, family conventions (signal timing,
  0.15%/side cost, split-half at 2021-01-01, NW-t lag 5, DSR vs
  trials), T1/T2/T3 exact rules, the frozen 4-stage equity funnel
  (PIT liveness ≤45d → top-quintile trailing-median turnover →
  tr_close>SMA200 & ATR14/raw_close≥0.005 → monthly EW cohort),
  scoring pipeline, paper+verdict contract, honesty notes.
- `experiments/trading-strategy-eval/trendline_eval.py` — phase-1
  reference scorer implementing the freeze exactly. `--selftest`
  validates mechanics only (NO performance metrics): 290 TR panels /
  5,119 cal days, 254 month-ends → 241 nonempty cohorts (median 24
  names), gap-free basket index, balanced entry/exit counts on all
  state machines. Scored window is **hard-capped at 2026-12-18** so
  the declared forward holdout 2026-12-19→2027-06-30 can never be
  contaminated. Scorecards emit scorecard-schema metrics + NW t +
  split-half + per-cell-ordinal DSR.
- `experiments/trading-strategy-eval/README.md` — scorer documented
  (selftest + phase-1 run commands).
- `docs/ssot/jobs/trading/2026-12-19-trendline-god-family-phase0.yml` —
  job evidence trail.

## Result

Phase 0 complete. The family is registered-before-score per the
program contract; phase-1 scoring is a separate dispatch that runs
`trendline_eval.py` (canonical 32 cells) and increments
`cumulative_scored_variants` by 32. Bugs caught and fixed during
mechanics validation: month-end selection must use last *trading* day
(resample values, not calendar labels — 90 month-ends were being
skipped, leaving stale cohorts); split-half must split at the frozen
2021-01-01, not the window midpoint; declared-sensitivity arithmetic
corrected (+14 → +32) in both registry note and report.

## How to verify

- `python3 -c "import json; json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))"` — parses; 21 strategies; `cumulative_scored_variants == 1119`.
- `uv run --no-project --with pandas --with numpy python experiments/trading-strategy-eval/trendline_eval.py --data "$DATA_DIR/gold-thb-usd-causality/data" --selftest` — mechanics report, no performance metrics.
- Freeze record: `docs/reports/trading-strategy-eval/trendline-god-family-phase0-2026-12-19.md`.

lessons:
- pandas `resample("ME").last()` on a date-indexed Series: use `.values` (last observed trading day per month), NOT `.index` (calendar month-end labels — weekends/holidays silently drop ~35% of month-ends and leave stale monthly cohorts).
- Frozen-contract details (split date, window caps) must be wired into the scorer explicitly — a midpoint split and uncapped "data end" both looked plausible but violate the registry text.
- Cross-check totals arithmetic when writing pending-trial notes into two places (registry JSON + report md) — +14 vs +32 discrepancy slipped through first pass.
- `uv run --no-project --with pandas --with numpy` is the working pattern for pandas scripts in dispatch worktrees (system python3 has no pandas).
