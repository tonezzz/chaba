# Donchian Flat-Gate Overlay on Incubate Books — Score + Verdict (2026-12-19)

Card: `trading-donchian-overlay-on-incubate-books` (OPS-2708) · Program:
`trading-strategy-evaluation-program` · Dispatch:
`dispatch-wt-25691219-180156-hypothesis-donchian-n120-low20`

Freeze record: `strategy-registry.json` entry `donchian-overlay`
registered 2026-12-19 BEFORE first score (register-before-score rule).
Scorer: `experiments/trading-strategy-eval/donchian_overlay_eval.py`
(reuses frozen `trendline_eval.donchian_position`, `score_wave1` MAI
machinery, `regime_overlay_eval` sector-book primitives).
Machine roll-up: `donchian-overlay-2026-12-19.json`
Per-cell gated-vs-base ledgers: `donchian-overlay-2026-12-19/ledger_*.csv` (8)

**Hypothesis under test:** the frozen T1 Donchian state machine
(n120-low20 / n55-low20) used as a *flat-gate* on incumbent incubate
books preserves most incumbent return while cutting drawdown — the
overlay captures T1's risk-reduction without needing to beat buy-hold.

## 1. Trials accounting

| | |
|---|---|
| `cumulative_scored_variants` before | 1151 |
| scored this run | **+8** (ordinals 1152–1159, per-cell counter_rule) |
| after | **1159** |
| canonical cells | 6 (O1 ×4 + O2 ×2) |
| conditional cells | +2 (O3) — see §5 deviation note |

DSR per cell vs `trials.cumulative` at its own ordinal; NW-t lag 5 on
overlay-minus-base return diff; split-half sign at 2021-01-01; scored
window hard-capped **2026-12-18** (holdout 2026-12-19 → 2027-06-30
untouched).

## 2. Headline results

**The hypothesis is partially confirmed — on exactly one gate.** The
idx-set100 Donchian gate improves every sector-mom12 expression it
touches: maxDD improves 5–17pp, Sharpe rises 0.02–0.07, and on the
mark-only book it flips the post-2021 split-half from negative
(−3.7%) to positive (+18.5%/+22.7%). The cost is return: gated books
keep only 52–81% of base cumulative return and time-in-market roughly
halves (57% → 27–31%).

**The idx-mai gate fails outright.** MAI dual-momentum is already a
self-timing trend book; stacking a second Donchian gate just whipsaws
it — return keep 60–68%, maxDD improvement ≤2.4pp, Sharpe *falls*
(0.625 → 0.52–0.57). T1's strong idx-mai legs (+8–51%, NW-t to +2.18)
do not transfer to overlay duty: the signal was already in the book.

**O3 (per-name cohort Donchian) is uninformative as an overlay test.**
The ungated basket-ew cohort incumbent is degenerate (−1.73% over
10.6y, maxDD −43.8% vs +18.65% bench) — there is no return to
preserve. The per-name gate does improve it on every absolute metric
(+13%/+24%, maxDD ~22pp better) but the gated-minus-base NW-t is
0.02–0.28 (insignificant) and the gated book itself stays far below
candidate scale (DSR ≤0.01). Reject on both cells.

**Verdicts: 4 incubate-forward, 4 reject, 0 candidate.** No cell kept
≥90% of base return, so nothing reaches the candidate bar. The four
incubate-forward cells are all idx-set100-gated sector-mom12
expressions — carried forward as *risk-overlay candidates* for the
tournament ledger, not as return strategies.

## 3. Full cell table (all 8 scored variants — no cherry-picking)

| cell | window | freq | base ret% | gated ret% | keep% | base maxDD% | gated maxDD% | ΔDD pp | base SR | gated SR | tim% base→gated | NWt diff | bench ret% | DSR@N | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `o1-markonly/idx-set100-n120-low20` | 2007-01→2026-12 | M | 362.69 | 260.87 | 72 | -37.41 | -20.30 | +17.11 | 0.562 | 0.616 | 57.3→28.0 | -0.69 | 120.36 | 0.266@1152 | incubate-forward |
| `o1-markonly/idx-set100-n55-low20` | 2007-01→2026-12 | M | 362.69 | 294.65 | 81 | -37.41 | -23.00 | +14.41 | 0.562 | 0.635 | 57.3→31.4 | -0.56 | 120.36 | 0.300@1153 | incubate-forward |
| `o1-basket/idx-set100-n120-low20` | 2007-01→2026-12-14 | D | 339.37 | 178.15 | 52 | -41.49 | -36.37 | +5.12 | 0.590 | 0.609 | 57.2→27.1 | -1.15 | 120.01 | 0.272@1154 | reject |
| `o1-basket/idx-set100-n55-low20` | 2007-01→2026-12-14 | D | 339.37 | 209.01 | 62 | -41.49 | -32.80 | +8.69 | 0.590 | 0.657 | 57.2→28.8 | -0.95 | 120.01 | 0.344@1155 | incubate-forward |
| `o2-mai/idx-mai-n120-low20` | 2015-06→2026-12-18 | D | 75.09 | 50.95 | 68 | -20.90 | -18.47 | +2.43 | 0.625 | 0.573 | 24.3→15.2 | -0.80 | -68.07 | 0.091@1156 | reject |
| `o2-mai/idx-mai-n55-low20` | 2015-06→2026-12-18 | D | 75.09 | 45.17 | 60 | -20.90 | -20.85 | +0.05 | 0.625 | 0.518 | 24.3→15.8 | -1.02 | -68.07 | 0.064@1157 | reject |
| `o3-basket-ew/per-name-n120-low20` | 2016-01→2026-12-18 | D | -1.73 | 13.05 | n/a | -43.78 | -21.93 | +21.85 | 0.077 | 0.203 | 99.2→37.3 | +0.02 | 18.65 | 0.004@1158 | reject |
| `o3-basket-ew/per-name-n55-low20` | 2016-01→2026-12-18 | D | -1.73 | 24.06 | n/a | -43.78 | -21.06 | +22.72 | 0.077 | 0.290 | 99.2→46.5 | +0.28 | 18.65 | 0.010@1159 | reject |

Base reproduction sanity (scorer-emitted): mark-only +362.69% vs
canonical +362.7%; basket +339.37% vs +339.4%; MAI +75.09% (matches
registry index_baseline). O3 base −1.73% is the frozen
`trendline_eval.run_basket` output for the ungated quintile cohort
book — degenerate incumbent, not a scorer bug (see §5).

Split-half detail worth noting: on mark-only the *base* book has
h1 +380.5% / h2 −3.7% (same_sign=false — the incumbent bleeds post-2021);
both gated variants are positive in both halves (n120: +194.2%/+22.7%,
n55: +233.1%/+18.5%). The gate's clearest value is regime protection in
the second decade, exactly the T1 signature.

## 4. Verdicts per variant

- **incubate-forward** — `o1-sector-mom12-markonly/idx-set100-n120-low20`,
  `…/idx-set100-n55-low20`, `o1-sector-mom12-basket/idx-set100-n55-low20`:
  real risk-adjusted benefit (maxDD −14 to −17pp, Sharpe +0.05–0.07,
  h2 bleed eliminated on mark-only) at a 19–38% cumulative-return cost.
  Whether that trade is worth it is a portfolio-level call → forward
  holdout / paper accumulation decides. n55 dominates n120 on every
  book (higher keep, similar DD cut, higher Sharpe).
- **reject** — `o1-basket/idx-set100-n120-low20` (keeps only 52%, DD
  cut just 5.1pp), both `o2-mai` cells (gate redundant on a
  self-timing book, Sharpe down), both `o3` cells (degenerate
  incumbent; overlay improvement not statistically significant).

Honesty note on NW-t: overlay-minus-base return diffs are negative
(−0.56…−1.15) on all profitable incumbents — expected, since the
overlay *sacrifices* return for drawdown. The hypothesis never claimed
return excess; the DD/Sharpe improvements are descriptive contract
stats, not NW-tested. DSR ≤0.34 everywhere — nothing near the 0.95
promotion bar, as expected for overlays.

## 5. O3 trigger deviation (process note)

The registered `o3_optional` trigger was: score only if ≥1 O1/O2 cell
keeps ≥90% of base return AND cuts maxDD ≥10pp. **It was not met** —
best keep is 81% (mark-only n55). The scorer's first implementation
used a broader "any incubate-forward verdict" rule and O3 was scored
before the registered bar was rechecked; the cells consumed trials
ordinals 1158–1159 and are recorded here as **exploratory evidence**,
flagged `registered_trigger_met: false` in the JSON `o3` block. This
is conservative for multiple testing (trials count went up, not down)
but is a deviation from the frozen conditional — recorded plainly per
the honesty rules.

## 6. Caveats

- Index legs are price-return series (no TR index exists) — same
  documented caveat as phase-1.
- The stock-basket ledger ends 2026-12-14 (last committed rebalance);
  O1-basket cells are scored to that date, not the 12-18 cap.
- Gate state machine runs full-history (causal, no warmup reset) —
  matches the frozen T1 convention.
- mark-only book is BoP lag=1 PIT with the bounded survivorship caveat
  carried from the sector-mom12 program.
- `time_in_market` = mean effective exposure (book invested × gate
  weight); the ~halving on gated cells is the overlay working as
  designed, not a data gap.

## 7. Artifacts / how to verify

- `donchian-overlay-2026-12-19.json` — machine roll-up (cells, deltas,
  NW-t, split, DSR, verdicts, trials, O3 deviation).
- `donchian-overlay-2026-12-19/ledger_*.csv` — per-cell gated-vs-base
  equity curves (8 files).
- `experiments/trading-strategy-eval/donchian_overlay_eval.py` — scorer;
  rerun:
  `python3 experiments/trading-strategy-eval/donchian_overlay_eval.py --data $DATA_DIR/gold-thb-usd-causality/data --out docs/reports/trading-strategy-eval --o3`
- `strategy-registry.json` — `donchian-overlay` entry (frozen rules),
  `trials.cumulative_scored_variants` 1151→1159, per-variant verdicts.
