# Wave 1 strategy scorecards — baseline daily evidence

Generated: `2026-12-14T09:30:42+00:00`
Data end: `2026-12-11`
Canonical brief: `Reports:Trading-Strategy-Evaluation-Program`

| God | window | return | benchmark | excess | CAGR | Sharpe | MaxDD | verdict | verification |
|---|---|---|---|---|---|---|---|---|---|
| Neglect/Liquidity God | 2016-01-04 → 2026-12-11 | 650.5% | 18.32% | 632.18% | 20.24% | 1.11 | -63.66% | paper | verified |
| Liquidity-Gated Momentum God | 2016-01-04 → 2026-12-11 | 15.68% | 18.32% | -2.64% | 1.34% | 0.18 | -50.14% | incubate | verified |
| MAI Dual-Momentum God | 2015-06-02 → 2026-12-11 | 75.09% | -67.9% | 142.99% | 4.98% | 0.63 | -20.9% | incubate | verified |
| SET Sector Momentum 12m + Regime Gate | 2007-01-31 → 2026-12-11 | 358.3% | 112.08% | 246.22% | 7.97% | 0.55 | -44.07% | incubate | insample-only |

## Reading guardrails

- Basket universes are current constituents only; survivorship bias inflates absolute returns.
- Basket scores use the existing month-end close rebalance convention, not a full intraday execution model.
- Basket position lots are rebalance-to-rebalance allocation windows; basket position episodes chain those lots while the same ticker remains selected, so episodes are the economic entry/exit evidence layer.
- MAI dual-momentum is signal-quality evidence only because MAI index is not directly tradable.
- These are baseline scorecards for comparison and paper prioritization, not real-money promotion decisions.

## Sensitivity notes

### Neglect/Liquidity God
- verdict: `paper`; verification: `verified`; definition `f368b207bc09828a`
- holdout: registered `2026-12-14`, holdout `—` → `—`
- verification: evaluation window ends 2026-12-11, before registry registration 2026-12-14
- evidence: total return +650.5% vs benchmark +18.3% over the tested window
- evidence: Sharpe 1.11 under the baseline daily close-to-close engine
- evidence: worth forward paper tracking, not yet promotion-grade because universe and execution caveats are material
- caveat: Current constituents only; delisted names absent. Treat absolute returns as an upper bound until the point-in-time universe layer lands.
- caveat: severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot
- detail: exposure 98.5%; rebalances 87
- `sensitivity:set50_stocks`: return 267.29% vs bench 23.18%, Sharpe 0.77, MaxDD -38.52%, window 2016-01-04 → 2026-12-11

### Liquidity-Gated Momentum God
- verdict: `incubate`; verification: `verified`; definition `df37464b69caead7`
- holdout: registered `2026-12-14`, holdout `—` → `—`
- verification: evaluation window ends 2026-12-11, before registry registration 2026-12-14
- evidence: total return +15.7% vs benchmark +18.3% over the tested window
- evidence: Sharpe 0.18 under the baseline daily close-to-close engine
- evidence: primary SET100 test did not beat its benchmark; SET50 sensitivity is positive, so the universe effect must be understood before paper priority is justified
- caveat: Current constituents only; delisted names absent. Treat absolute returns as an upper bound until the point-in-time universe layer lands.
- caveat: severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot
- detail: exposure 98.5%; rebalances 87
- `sensitivity:set50_stocks`: return 118.5% vs bench 23.18%, Sharpe 0.46, MaxDD -39.42%, window 2016-01-04 → 2026-12-11

### MAI Dual-Momentum God
- verdict: `incubate`; verification: `verified`; definition `61b3224a20e2bf29`
- holdout: registered `2026-12-14`, holdout `—` → `—`
- verification: evaluation window ends 2026-12-11, before registry registration 2026-12-14
- evidence: total return +75.1% vs benchmark -67.9% over the tested window
- evidence: Sharpe 0.63 under the baseline daily close-to-close engine
- evidence: mild positive historical candidate, but execution proxy unresolved and forward OOS remains the deciding evidence
- caveat: MAI index is not directly tradable. This is signal-quality evidence only until an executable proxy is chosen.
- detail: exposure 24.31%; roundtrips 54; win 42.59%
- `trailing-10y`: return 49.53% vs bench -65.69%, Sharpe 0.55, MaxDD -20.9%, window 2016-12-13 → 2026-12-11

### SET Sector Momentum 12m + Regime Gate
- verdict: `incubate`; verification: `insample-only`; definition `cdfb38eb186a7ca4`
- verification: no closed pre-registration window and no frozen holdout; result is in-sample only
- evidence: total return +358.3% vs benchmark +112.1% over the tested window
- evidence: Sharpe 0.55 under the baseline daily close-to-close engine
- evidence: weak-positive sector momentum conditioned on SET regime; mark-only sector-level evidence, gate selected in-sample, forward OOS accumulating via set-sector-paper
- caveat: regime6m gate and variant were selected on the same 2007->2026 window; in-sample selection bias applies
- detail: exposure 57.32%
