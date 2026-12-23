# Trendline God Family — Phase 0 Freeze (2026-12-19)

Card: `trading-trendline-god-family` (OPS-2660) · Program:
`trading-strategy-evaluation-program` · Dispatch:
`phase-0-freeze-semantics` (mn01 worktree)

**Phase 0 scope: freeze semantics BEFORE any scoring.** This document is
the freeze record. No variant in this family has been scored; the
trials counter is unchanged at `cumulative_scored_variants = 1119`.
Phase 1 (scoring) is a separate dispatch and may only run the
pre-registered cells below.

Tony's gate decision (board request
`two-ambiguities-gate-phase-0-pick-the-tr-8c27bd`, answered 2026-12-19):
**FULL FAMILY** — Donchian breakout + regression channel as
first-class candidates; pivot-trendline break/retest included but
phase-2 gated on T1/T2 life; index-level variants allowed alongside the
top-liquidity stock basket.

---

## 1. Registered candidates (strategy-registry.json)

| id | role | expressions | grid | canonical scored cells |
|---|---|---|---|---|
| `trend-donchian` | T1 full family | idx-set50, idx-set100, idx-mai, basket-ew | N∈{55,120} × exit∈{low-10, low-20, atr-trail-3} | 6×4 = **24** |
| `trend-donchian-index` | T4 index-only alias of T1 | idx-set50, idx-set100, idx-mai | same 6 cells | shares T1's 18 index cells (**+0**, dedup) |
| `trend-regression-channel` | T2 | same 4 expressions | L∈{20,60} | 2×4 = **8** |
| `trend-pivot-trendline` | T3 phase-2 gated | idx legs only | 1 canonical cell (+1 declared retest variant) | **0** until gate opens |

Phase-1 expected trials increment: **+32** canonical (1119 → 1151).
Declared sensitivities, each +1 per cell if run: top-decile funnel
cohort (+6 T1 basket, +2 T2 basket) and pre-2016 index history
(+18 T1 index legs, +6 T2 index legs) → +32 sensitivity cells;
worst case **+64** total if every declared sensitivity runs.

## 2. Frozen family conventions (all candidates)

- **Signal timing**: indicators at close *t* use bars ≤ *t* only;
  position transitions at close *t* earn from close *t*→*t+1* (repo
  convention, identical to `score_wave1.run_mai`).
- **Position**: long-only 100% notional or flat cash. No leverage,
  no shorts.
- **Cost**: 0.15%/side per unit |Δw| (`COST_BASKET` convention). Index
  legs charge per flip; basket legs additionally charge monthly
  cohort-rebalance turnover. Top-quintile cohort ⇒ flat rate adequate;
  ADV-participation sensitivity stays available via
  `capacity_analysis.py`.
- **Window**: 2016-01-04 → data end for ALL expressions (comparable to
  the PIT basket evidence base). The scorer hard-caps the scored
  window at **2026-12-18** (last trading day before the declared
  holdout) so backtest evidence can never contaminate the forward
  holdout regardless of how far data end runs.
- **Prices**: stock legs `set_pit_stocks_tr` `tr_close`
  (total-return); indexes are price-return (no TR index exists —
  documented caveat, conservative direction).
- **Split-half**: sign check at 2021-01-01.
- **Stats pipeline**: scorecard-schema metrics → day-level
  Newey-West *t* on daily active return (lag 5) → split-half sign →
  `deflated_sharpe.py` vs `trials.cumulative` at scoring time.
- **Oracle**: `oracle_replay.py` basket-position episodes for basket
  expressions; documented N/A for index legs.
- **Holdout/OOS**: insample evidence ends at data end, capped at
  2026-12-18 by the scorer; forward paper holdout declared
  **2026-12-19 → 2027-06-30** per survivor.

## 3. T1 — Donchian channel breakout (`trend-donchian`)

Close-based channel, uniform across index OHLC and the close-only
basket index (chosen so one rule covers all expressions; slightly more
conservative than a highest-high channel):

- `entry_level_N(t) = max(close_{t-N..t-1})`, `exit_low_M(t) =
  min(close_{t-M..t-1})` — both exclude bar *t*.
- **Entry**: flat → long at close *t* when `close_t >
  entry_level_N(t)`, N ∈ {55, 120}.
- **Exits** (exactly one per cell):
  - `donchian-low-10`: `close_t < exit_low_10(t)`
  - `donchian-low-20`: `close_t < exit_low_20(t)`
  - `atr-trail-3`: `close_t < max(close_u, u∈[entry..t]) −
    3.0·ATR14_t`; ATR14 = mean TR over last 14 bars incl *t*
    (TR = max(h−l, |h−c_prev|, |l−c_prev|) on OHLC; |Δclose| on the
    close-only basket index).
- Re-entry allowed after any exit; no cooldown; max one position.

## 4. T4 — index-only variant (`trend-donchian-index`)

Identical rules, expressions restricted to the three index legs. It
shares scored cells with T1's index legs — registered separately so
index evidence can promote to paper without waiting on basket
machinery. **Zero additional trials.**

## 5. T2 — OLS regression channel (`trend-regression-channel`)

Per series at close *t*: OLS of close on bar index over trailing L
bars (L ∈ {20, 60}); slope `b_t`, fitted `fitted_t`, residual σ
(population, ddof=0); `upper = fitted + 2σ`, `lower = fitted − 2σ`.

- **Entry**: flat → long when `b_t > 0` AND `close_{t-1} >
  fitted_{t-1}` (was above mean — a pullback, not a breakdown) AND
  `close_t ≤ fitted_t` AND `close_t ≥ lower_t` (same-bar crashes
  through the lower band do not qualify).
- **Exit**: `b_t < 0` OR `close_t < lower_t`. No take-profit on the
  upper band — trend exit only.

## 6. T3 — pivot-trendline (`trend-pivot-trendline`, PHASE-2 GATED)

Canonical definition frozen now (5-bar fractal pivots confirmed at
*i+2*, anchor = line through two most recent confirmed pivot lows,
valid only when slope > 0; break entry = close crosses above extended
line; exit = close below most recent confirmed pivot low). **Do not
score in phase 1** — eligible only if T1/T2 produce ≥1 contract
survivor. Phase 2 may re-freeze parameters before its first score;
after that the frozen definition stands. Retest entry is a declared
variant (+1 scored variant if used), not canonical.

## 7. Equity selection funnel (frozen — basket expression only)

1. **PIT universe**: `set_pit_stocks_tr` tickers (290; delisted names
   kept) with raw liveness ≤45 calendar days — PIT by construction,
   no membership gate needed. Index tickers absent from the TR panel.
2. **Liquidity floor**: at each month-end, trailing median daily
   turnover THB (raw `close×volume`, 252d window, ≥126 obs) — keep
   **top quintile** (≥80th pct). Top-decile = declared sensitivity.
   (Direction is TOP liquidity — opposite of the
   `god-pit-liquidity-premium` bottom-decile premium study.)
3. **Trend-eligibility prefilter**: same month-end, keep
   `tr_close > SMA200` AND `ATR14/raw_close ≥ 0.005`.
4. **Basket**: cohort EW, effective next trading day, monthly
   refresh, drift intra-month; empty cohort → basket index earns 0.
   Basket index `B_t` = cumulative product of cohort EW mean TR
   returns — a close-only series, so T1/T2 rules apply uniformly.

## 8. Scoring pipeline (phase 1, frozen order)

`experiments/trading-strategy-eval/trendline_eval.py` is the reference
implementation of this freeze — **mechanics validated 2026-12-19 via
`--selftest`** (290 TR panels, 254 month-ends → 241 nonempty funnel
cohorts, median 24 names; basket index gap-free over 5,119 days; all
signal state machines produce balanced entries/exits). `--selftest`
computes NO performance metrics — scoring has not run.

Phase-1 run (separate dispatch): canonical grid → per-cell daily
ledgers + scorecards → day-level NW *t* on active returns → split-half
sign at 2021-01-01 → DSR vs `trials.cumulative` (re-read at scoring
time, per-cell ordinal) → basket Oracle replay for basket cells →
registry `cumulative_scored_variants` += 32 → all variants reported,
not just the best.

## 9. Paper + verdict contract

- Survivors stay `status=candidate` → forward ledger job per the
  `edge-exhaust-mai-ord100-paper` precedent (insample backfill + OOS
  accumulation; job install evidence required in done-when).
- Verdict via the wave-2 seven-point tournament contract
  (`wave2_tournament.py` items: frozen rules, cost model, PIT,
  Oracle, OOS separation, multiple-testing honesty, forward paper
  plan) → paper / incubate / reject. No promote-on-insample —
  program-ledger-2026-12-18: calendar time is the binding constraint.

## 10. Honesty notes

- Stock-level trend timing already failed once (`stock-trend`,
  `p-it-artifact`). The ONLY equity expression here is **index-level
  timing on a diversified basket** — per-stock Donchian/regression
  signals are explicitly NOT pre-registered.
- Index legs are price-return (no TR index) — understates index trend
  returns slightly; conservative direction, documented.
- MAI legs are signal-quality only (no tradable proxy — same caveat
  class as `mai-dual-momentum`).
- Turnover ranks use unadjusted `close×volume`; CA windows can distort
  ranks (bounded caveat carried from the liquidity-premium study).
- Every grid cell above is pre-registered; any post-freeze parameter
  change = a NEW registration, never a silent edit.
