# VI Quality-Value God — unified scorecard (2026-12-15)

Card `god-vi-quality-value` (OPS-2452). Brings the VI quality/value
selection God under the trading-strategy-evaluation contract
(`Reports:Trading-Strategy-Evaluation-Program`). Machine-readable
scorecard: `scorecard.json` (schema `trading-strategy-scorecard/v1`,
definition hash `e498146a82bdc71c`).

## What is being scored

The **live `vi-paper.py` selector** — vi-score.py v1 absolute
quality/value/dividend score (0–100) + intrinsic-value gate, TH-only
top-80 siamchart-turnover universe, score≥60 & price≤0.77·IV gated
book (top-quintile fallback when <5 pass), equal-weight, quarterly
rebalance, 0.4% round-trip on one-side turnover. Horizon H3–H4
months–years — a selection input, not a timing trigger. Layer-2 entry
trigger excluded per program policy.

## Canonical evidence — PIT book sim

`scripts/vi-th-pit-book.py` (card edge-exhaust-vi-th-pit-book)
simulated the exact live rule on a **true point-in-time TH universe**
(SET50/SET100 `members_on` ∪ PIT top-80 trailing-turnover from
`set_pit_stocks`; delisted names included) with total-return prices
(`vi-th-pit-book-tr-2026-12-15.json`, window 2022-06-30 → 2026-12-14,
18 quarterly rebalances):

| leg | universe | scorer | total | bench | excess | CAGR | Sharpe | maxDD | q-hit% |
|---|---|---|---|---|---|---|---|---|---|
| **canonical** | pit | v1abs (live) | **−0.2%** | −10.6% | **+10.4pp** | −0.04% | 0.09 | −47.2% | 72.2% |
| sensitivity | pit | rank | +36.4% | −10.6% | +47.0pp | +7.2% | 0.48 | −26.9% | 61.1% |
| sensitivity | current80 | v1abs | +61.8% | +29.5% | +32.2pp | +11.4% | 0.70 | −25.9% | 61.1% |
| sensitivity | current80 | rank | +56.6% | +29.5% | +27.1pp | +10.6% | 0.68 | −27.5% | 50.0% |

Turnover: mean one-side 33.5%/rebalance (v1abs PIT), cost drag
0.45pp/yr, total cost 2.0% of NAV over the window.

## Regime splits (canonical pit:v1abs, book vs bench)

| year | book | bench | excess | hit |
|---|---|---|---|---|
| 2022 | −7.2% | +3.9% | −11.1pp | no |
| 2023 | −10.1% | −15.8% | +5.7pp | yes |
| 2024 | −17.5% | −9.7% | −7.9pp | no |
| 2025 | +7.8% | −13.2% | +21.0pp | yes |
| 2026 | +34.5% | +30.4% | +4.2pp | yes |

Edge is episodic — it carried 2023/2025/2026 and gave it back in
2022/2024. Consistent with the vi-sector-decay finding that the edge
decayed into 2025 cohorts before reasserting.

## Survivorship / PIT audit (done BEFORE trusting numbers)

Sibling dispatches completed the audit the same day; the scorecard
rests on their artifacts:

- `docs/reports/edge-exhaust/vi-th-pit-book-2026-12-15.md` — book-level
  PIT sim on current80 vs true-PIT universes, both scorer semantics.
- `docs/reports/edge-exhaust/pit-universe-delisted-2026-12-15.md` —
  source audit: prices for delisted names fully covered by
  `set_pit_stocks`; fundamentals NOT obtainable for 12 long-delisted
  candidates (dark cohort = 3.6% of candidate-quarters). Honest PIT
  bench is 2.0pp *worse* than reported; book contamination under the
  expected pick-share ~1.2–3.0pp — net residual ~1–3pp on excess.
  v1abs survivorship bound on excess: 15–24pp across scenarios.
- `docs/reports/edge-exhaust/vi-score-pit-audit-2026-12-15.md` — TH
  scorer keys fundamentals on fiscal period-end (no filed date in
  Yahoo payload); backtests' 150d publication lag is the PIT guard;
  live scorer is clean but ~8 months stale.

**Audit verdict:** the VI panel is NOT free of survivorship bias — the
live top-80 turnover universe is today's survivors by construction —
but the PIT rescore bounds it: v1abs excess drops from +32.2pp
(current80) to +10.4pp (PIT), and the residual dark-cohort error is
small. Numbers above are the honest read.

## Holdout registration (BEN-2418 hygiene)

- `registered: 2026-12-13` — exact rules frozen at vi-paper.py
  go-live (constants GATE_SCORE=60, MOS_RATIO=0.77, MIN_GATE=5,
  QUINTILE=0.20, COST_RT=0.004 unchanged since).
- `holdout_start: 2026-12-13`, `holdout_end: null` (open) — the live
  paper ledger `docs/reports/vi-paper-ledger.json` IS the frozen
  forward OOS window; kill criteria + shadow-variant promotion bar
  already wired in `vi-paper.py`.
- Verification state: **insample-only** — evidence window ends
  2026-12-14 (post-freeze by one day) and the holdout has ~2 trading
  days. Re-score when ≥4 quarterly refreshes accumulate.

## Verdict recommendation: INCUBATE (keep paper-trading)

Not adopt (PIT absolute return ≈ flat, Sharpe 0.09, maxDD −47%), not
reject (positive +10.4pp excess vs an honest bench that itself lost
money, 72% quarterly hit, no kill signal, and the rank-scorer variant
shows the selection signal has real information). The live paper
track is already the correct next step; its kill/promotion machinery
decides. Do NOT promote the rank scorer or any respec without a
registered variant + forward race.

## Prior evidence folded in

- `docs/reports/vi-eval-2026-12-14.md` — 13-strategy cross-sectional
  eval: vi-v1 net excess CAGR +6.7%/yr, IC +0.187 @12m, but DSR 0.68
  and fails under conservative effective-n (overlapping windows).
- `docs/reports/vi-verdict-report-2026-12-14.md` — verdict calibration
  surface (2 open watch verdicts).
- `docs/reports/vi-paper-ledger.json` + `vi-scoreboard-2026-12-15.md` —
  forward book: 2026-12-11→13, −0.15% vs bench 0.00% (2 obs, honest
  null territory).

## How to verify

- `scorecard.json` validates against
  `experiments/trading-strategy-eval/scorecard-schema.json`.
- Registry: `experiments/trading-strategy-eval/strategy-registry.json`
  → `strategies[id=vi-quality-value]`.
- Numbers trace to
  `docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`
  (`sims["pit:v1abs"]`).
