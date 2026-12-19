# Trendline God Family — Phase 1 Score + Verdict (2026-12-19)

Card: `trading-trendline-god-family-phase1-score` (OPS-2692) · Program:
`trading-strategy-evaluation-program` · Dispatch:
`run-experiments-trading-strate` (con01 worktree)

Freeze record (the contract):
`docs/reports/trading-strategy-eval/trendline-god-family-phase0-2026-12-19.md`
Scorer: `experiments/trading-strategy-eval/trendline_eval.py`
Oracle: `experiments/trading-strategy-eval/trendline_oracle.py`
Machine roll-up: `trendline-god-family-phase1-2026-12-19.json`
Per-cell scorecards + ledgers: `trendline-phase1/trendline-scorecards.{json,md}`,
`trendline-phase1/ledger_*.csv` (32), `trendline-phase1/trendline-oracle-replay.{json,md}`,
`trendline-phase1/trendline-oracle-episodes.csv`

**Phase-1 scope honored: canonical 32 cells ONLY** (trend-donchian 24 +
trend-regression-channel 8). `trend-donchian-index` shares T1's 18 index
cells (+0 dedup). `trend-pivot-trendline` (T3) stays phase-2 gated — 0
cells scored. **No sensitivities run** (decile cohort / pre-2016 window):
no canonical cell approached any promotion bar, so a sensitivity could
not change any verdict — see §5.

## 1. Trials accounting

| | |
|---|---|
| `cumulative_scored_variants` before | 1119 |
| scored this run | **+32** (ordinals 1120–1151, per-cell counter_rule) |
| after | **1151** |
| `pending_pre_registrations` | reconciled — `trendline-god-family` +32 consumed; sensitivities remain declared-but-unrun |

DSR is computed per cell against `trials.cumulative` at that cell's own
ordinal (registry `counter_rule`), NW *t* lag 5 on daily active return,
split-half sign at 2021-01-01. Scored window hard-capped **2026-12-18**;
the declared forward holdout **2026-12-19 → 2027-06-30** was untouched
(data end = cap, so nothing was excluded).

## 2. Headline results

**T1 Donchian — not falsified, no demonstrated excess.** All 18
tradeable cells (idx-set50, idx-set100, basket-ew) have **negative**
Newey-West *t* on daily active return vs their own benchmark
(−0.83…−0.10): the timing never beats buy-and-hold on a daily
risk-adjusted basis. What it DOES do consistently: cut max drawdown
~40–60% vs benchmark (e.g. basket-ew n120-low20 −25.9% vs −45.0%;
idx-set100 n120-low20 −17.3% vs −45.0%) — the classic trend-following
signature in a mostly-bull sample. Best tradeable cells: basket-ew
n120-donchian-low-20 +23.0%/Sharpe 0.31 (vs +18.65%/0.18 bench) and
idx-set100 n55-low20 +26.0%/0.30 (+7.3pp excess). The idx-mai legs are
uniformly strong — +8.2%…+50.8%, Sharpe 0.14–0.58 vs a −60.1%/−0.45
bench, NW-t up to +2.18 — the mechanism verifiably engages in the MAI
bear regime, but MAI has no tradable proxy (signal-quality only).

**T2 regression-channel — falsified.** Negative net total return on
every tradeable expression: idx-set50 −38.7%/−29.2%, idx-set100
−34.6%/−19.4%, basket-ew −31.7%/+4.3% (L20/L60). L20 cells churn
69–87 round-trips per expression — pullback entries fire repeatedly in
chop and the slope flips before pullbacks resolve. NW-t −1.71…−0.49,
DSR = 0.0 everywhere. Same falsification class as mean-reversion:
economic, not a contract failure.

**Oracle (basket cells, 289 episodes).** Median actual episode is a
small loser in every cell (−0.35%…−1.53% net); mean −0.13%…+1.49%;
win rate 33–47%. Hindsight oracle median +1.7%…+4.4% per window — the
signal captures little of the available per-episode timing. T2 basket
L20 is the worst (82 episodes, net mean −0.43%, win 26%). Index legs
N/A per freeze (single-instrument mark-only expressions).

**DSR.** Nothing clears the 0.95 bar — max 0.0896 (idx-mai
n120-donchian-low-20, untradable); max on a tradeable expression 0.0119
(basket-ew n120-low20). Expected at trials N≈1150; recorded for the
ledger, not as a surprise.

## 3. Full cell table (all 32 scored variants — no cherry-picking)

| cell | window | ret% | CAGR% | Sharpe | maxDD% | benchRet% | benchSR | excesspp | NWt | split h1/h2 | DSR@N | expo% |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `trend-donchian/idx-set50/n55-donchian-low-10` | 2016-01-04→2026-12-18 | 5.44 | 0.48 | 0.11 | -23.88 | 23.44 | 0.2 | -18.0 | -0.57 | 10.85/-4.88 | 0.0018@1120 | 20.62 |
| `trend-donchian/idx-set50/n55-donchian-low-20` | 2016-01-04→2026-12-18 | 7.14 | 0.63 | 0.12 | -28.1 | 23.44 | 0.2 | -16.3 | -0.54 | 0.4/5.1 | 0.0019@1121 | 33.2 |
| `trend-donchian/idx-set50/n55-atr-trail-3` | 2016-01-04→2026-12-18 | 3.5 | 0.31 | 0.08 | -29.2 | 23.44 | 0.2 | -19.94 | -0.61 | 6.45/-2.77 | 0.0013@1122 | 29.59 |
| `trend-donchian/idx-set50/n120-donchian-low-10` | 2016-01-04→2026-12-18 | -4.77 | -0.45 | -0.06 | -22.39 | 23.44 | 0.2 | -28.21 | -0.77 | 2.2/-6.83 | 0.0002@1123 | 14.04 |
| `trend-donchian/idx-set50/n120-donchian-low-20` | 2016-01-04→2026-12-18 | 4.94 | 0.44 | 0.1 | -21.42 | 23.44 | 0.2 | -18.5 | -0.58 | -2.87/6.42 | 0.0016@1124 | 24.97 |
| `trend-donchian/idx-set50/n120-atr-trail-3` | 2016-01-04→2026-12-18 | -7.49 | -0.71 | -0.09 | -24.44 | 23.44 | 0.2 | -30.93 | -0.83 | -1.47/-6.11 | 0.0002@1125 | 21.14 |
| `trend-regression-channel/idx-set50/L20` | 2016-01-04→2026-12-18 | -38.67 | -4.36 | -0.57 | -46.13 | 23.44 | 0.2 | -62.1 | -1.71 | -19.42/-23.89 | 0.0@1126 | 27.64 |
| `trend-regression-channel/idx-set50/L60` | 2016-01-04→2026-12-18 | -29.16 | -3.1 | -0.48 | -38.73 | 23.44 | 0.2 | -52.6 | -1.36 | -15.68/-17.25 | 0.0@1127 | 23.66 |
| `trend-donchian/idx-set100/n55-donchian-low-10` | 2016-01-04→2026-12-18 | 0.04 | 0.0 | 0.03 | -23.61 | 18.65 | 0.18 | -18.61 | -0.6 | 8.01/-7.38 | 0.0008@1128 | 21.56 |
| `trend-donchian/idx-set100/n55-donchian-low-20` | 2016-01-04→2026-12-18 | 25.97 | 2.13 | 0.3 | -20.59 | 18.65 | 0.18 | 7.31 | -0.1 | 5.94/17.1 | 0.0113@1129 | 35.16 |
| `trend-donchian/idx-set100/n55-atr-trail-3` | 2016-01-04→2026-12-18 | 7.19 | 0.64 | 0.12 | -28.8 | 18.65 | 0.18 | -11.46 | -0.45 | 11.33/-3.72 | 0.0021@1130 | 31.52 |
| `trend-donchian/idx-set100/n120-donchian-low-10` | 2016-01-04→2026-12-18 | -10.78 | -1.04 | -0.17 | -25.77 | 18.65 | 0.18 | -29.44 | -0.82 | -0.85/-10.02 | 0.0@1131 | 15.44 |
| `trend-donchian/idx-set100/n120-donchian-low-20` | 2016-01-04→2026-12-18 | 16.13 | 1.37 | 0.24 | -17.33 | 18.65 | 0.18 | -2.53 | -0.29 | 0.92/13.32 | 0.0063@1132 | 27.12 |
| `trend-donchian/idx-set100/n120-atr-trail-3` | 2016-01-04→2026-12-18 | -6.5 | -0.61 | -0.07 | -25.73 | 18.65 | 0.18 | -25.15 | -0.73 | 1.32/-7.72 | 0.0002@1133 | 23.7 |
| `trend-regression-channel/idx-set100/L20` | 2016-01-04→2026-12-18 | -34.62 | -3.8 | -0.49 | -45.35 | 18.65 | 0.18 | -53.27 | -1.5 | -19.18/-19.1 | 0.0@1134 | 26.37 |
| `trend-regression-channel/idx-set100/L60` | 2016-01-04→2026-12-18 | -19.43 | -1.95 | -0.31 | -30.82 | 18.65 | 0.18 | -38.09 | -1.03 | -5.48/-16.06 | 0.0@1135 | 24.38 |
| `trend-donchian/idx-mai/n55-donchian-low-10` | 2016-01-04→2026-12-18 | 8.16 | 0.72 | 0.14 | -24.26 | -60.08 | -0.45 | 68.24 | 1.59 | -2.31/10.28 | 0.0024@1136 | 19.49 |
| `trend-donchian/idx-mai/n55-donchian-low-20` | 2016-01-04→2026-12-18 | 28.31 | 2.3 | 0.32 | -31.95 | -60.08 | -0.45 | 88.39 | 2.01 | 8.03/18.3 | 0.0127@1137 | 28.88 |
| `trend-donchian/idx-mai/n55-atr-trail-3` | 2016-01-04→2026-12-18 | 23.1 | 1.92 | 0.28 | -27.53 | -60.08 | -0.45 | 83.18 | 1.89 | 5.22/16.53 | 0.0096@1138 | 28.13 |
| `trend-donchian/idx-mai/n120-donchian-low-10` | 2016-01-04→2026-12-18 | 18.66 | 1.57 | 0.31 | -15.37 | -60.08 | -0.45 | 78.74 | 1.68 | -7.05/27.16 | 0.0129@1139 | 11.0 |
| `trend-donchian/idx-mai/n120-donchian-low-20` | 2016-01-04→2026-12-18 | 50.79 | 3.82 | 0.58 | -18.47 | -60.08 | -0.45 | 110.88 | 2.18 | 9.36/37.35 | 0.0896@1140 | 16.15 |
| `trend-donchian/idx-mai/n120-atr-trail-3` | 2016-01-04→2026-12-18 | 42.24 | 3.27 | 0.55 | -13.51 | -60.08 | -0.45 | 102.33 | 2.04 | 2.96/37.61 | 0.0741@1141 | 14.76 |
| `trend-regression-channel/idx-mai/L20` | 2016-01-04→2026-12-18 | -23.52 | -2.42 | -0.29 | -29.69 | -60.08 | -0.45 | 36.57 | 0.98 | -1.41/-22.42 | 0.0@1142 | 22.91 |
| `trend-regression-channel/idx-mai/L60` | 2016-01-04→2026-12-18 | 2.61 | 0.24 | 0.07 | -33.03 | -60.08 | -0.45 | 62.69 | 1.51 | -3.28/5.67 | 0.0011@1143 | 22.31 |
| `trend-donchian/basket-ew/n55-donchian-low-10` | 2016-01-04→2026-12-18 | 7.76 | 0.68 | 0.14 | -24.95 | 18.65 | 0.18 | -10.89 | -0.41 | 1.08/6.61 | 0.0023@1144 | 23.48 |
| `trend-donchian/basket-ew/n55-donchian-low-20` | 2016-01-04→2026-12-18 | 12.35 | 1.07 | 0.17 | -23.12 | 18.65 | 0.18 | -6.3 | -0.32 | -8.65/21.0 | 0.0033@1145 | 32.27 |
| `trend-donchian/basket-ew/n55-atr-trail-3` | 2016-01-04→2026-12-18 | -7.14 | -0.67 | -0.07 | -27.32 | 18.65 | 0.18 | -25.8 | -0.71 | -4.24/-3.03 | 0.0002@1146 | 20.62 |
| `trend-donchian/basket-ew/n120-donchian-low-10` | 2016-01-04→2026-12-18 | 15.26 | 1.31 | 0.25 | -20.03 | 18.65 | 0.18 | -3.39 | -0.3 | 13.22/1.81 | 0.0076@1147 | 18.37 |
| `trend-donchian/basket-ew/n120-donchian-low-20` | 2016-01-04→2026-12-18 | 23.01 | 1.91 | 0.31 | -25.88 | 18.65 | 0.18 | 4.35 | -0.16 | 4.31/16.02 | 0.0119@1148 | 24.19 |
| `trend-donchian/basket-ew/n120-atr-trail-3` | 2016-01-04→2026-12-18 | 0.45 | 0.04 | 0.04 | -21.28 | 18.65 | 0.18 | -18.21 | -0.57 | 9.63/-8.38 | 0.0008@1149 | 15.74 |
| `trend-regression-channel/basket-ew/L20` | 2016-01-04→2026-12-18 | -31.68 | -3.42 | -0.41 | -47.51 | 18.65 | 0.18 | -50.34 | -1.32 | -21.45/-13.02 | 0.0@1150 | 31.48 |
| `trend-regression-channel/basket-ew/L60` | 2016-01-04→2026-12-18 | 4.32 | 0.39 | 0.09 | -27.02 | 18.65 | 0.18 | -14.34 | -0.49 | 6.99/-4.08 | 0.0014@1151 | 28.02 |

## 4. Seven-point contract verdicts (wave-2 contract)

| candidate | rules-frozen | cost | PIT | oracle | OOS-sep | mult-test | paper-plan | verdict |
|---|---|---|---|---|---|---|---|---|
| trend-donchian (T1) | ✅ | ✅ | ✅ | ✅ basket ep / N/A idx | ✅ cap+holdout+split | ✅ +24 counted | n/a (no job rec.) | **incubate-forward (weak)** |
| trend-donchian-index (T4) | ✅ shared | ✅ | ✅ | N/A (index legs) | ✅ | ✅ +0 dedup | n/a | **incubate-forward** (inherits T1) |
| trend-regression-channel (T2) | ✅ | ✅ | ✅ | ✅ basket ep / N/A idx | ✅ | ✅ +8 counted | n/a (reject) | **reject** |
| trend-pivot-trendline (T3) | ✅ frozen, unscored | — | — | — | — | 0 scored | — | **stays gated** |

### trend-donchian — incubate-forward (weak)

Keep `status=candidate`. The declared forward holdout
2026-12-19 → 2027-06-30 accrues **by retrospective re-score** at window
end (the scorer is deterministic on frozen rules; no live job is
justified by this evidence). Reassess at holdout end. Explicitly NOT
`candidate-for-paper`: no cell earns a dedicated forward paper-ledger
job — best tradeable evidence is ≈B&H total return with ~half the
drawdown and negative daily-active NW-t everywhere.

Rationale for not rejecting outright: unlike T2, T1 was not
falsified — it made money, cut drawdowns systematically, and its
mechanism verifiably engaged in the MAI bear leg (+8–51% while MAI
B&H lost 60%). The 2016–2026 SET sample under-weights crash regimes,
which is exactly where trend timing's payoff lives. The cost of
incubation is ~zero; the cost of a wrong reject is losing a
risk-overlay mechanism that behaved as designed. If a future card
wants cheap forward marking, the `shadow_alerts.py` lane can carry it.

**T3 gate stays CLOSED** — the gate requires ≥1 *contract survivor*
(paper-grade evidence); T1's weak-incubate does not qualify.

### trend-regression-channel — reject

Registry `status -> reject`. Falsified on every tradeable expression
(negative net returns, whipsaw churn, NW-t −1.71…−0.49, DSR 0). Do not
re-test L∈{20,60} pullback variants on this machinery without a new,
differently-motivated edge hypothesis (new card required).

## 5. Sensitivities — decision: NOT RUN

Declared sensitivities (each +1 trials/cell): top-decile funnel cohort
(+6 T1 basket, +2 T2 basket) and pre-2016 index history (+18 T1 index,
+6 T2 index) = +32 worst case. **Not run**: the canonical results give
no cell within an order of magnitude of a promotion bar (max tradeable
DSR 0.012, max tradeable Sharpe 0.31 ≈ bench), so no sensitivity could
flip any verdict — it would spend +32 trials for zero decision value.
The declarations remain in the registry for a future phase if a
survivor ever emerges. `cumulative_scored_variants` = **1151** exactly
as scoped.

## 6. Caveats / honesty notes

- Index legs are price-return (no TR index exists) — understates index
  trend returns slightly; conservative direction, carried from freeze.
- MAI legs are signal-quality only — no tradable proxy; their strong
  numbers are evidence the *mechanism* engages, not a tradeable claim.
- Basket legs charge monthly cohort-rebalance turnover; the Oracle
  charges oracle episodes flat 0.15%/side only (path-dependent cohort
  cost not charged to oracle — flatters oracle capture slightly).
- Basket-ew median episode is negative even where portfolio totals are
  positive — trend payoff is convex (few large winners); judged at
  portfolio level per program convention, episode stats reported for
  honesty.
- Scored window ends 2026-12-18 = last trading day before the declared
  holdout; nothing post-2026-12-18 was touched. All 32 cells reported,
  not just the best.
- One scorer fix this run: `score_expression_single` passed the OHLC
  frame instead of `df["close"]` to `run_single` (latent bug —
  `--selftest` never exercises the ledger path); semantics unchanged.

## 7. Artifacts

- `trendline-phase1/trendline-scorecards.json` — 32 scorecard-schema
  scorecards (schema `trading-strategy-scorecard/v1`, wave 2,
  verification=verified)
- `trendline-phase1/trendline-scorecards.md` — human summary
- `trendline-phase1/ledger_trend-*.csv` — 32 daily equity ledgers
- `trendline-phase1/trendline-oracle-replay.{json,md}` +
  `trendline-oracle-episodes.csv` — 289 basket-cell episodes
- `trendline-god-family-phase1-2026-12-19.json` — machine roll-up
- Registry: `multiple_testing.trials.cumulative_scored_variants` 1119→1151,
  `pending_pre_registrations` reconciled, T2 status→reject, T1/T4
  verdict notes, T3 gate note
- Wiki: per-God pages for the family under
  `Reports:Trading-Gods/` (generated by `god_wiki_pages.py`)
