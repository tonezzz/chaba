# Wave 1 strategy scorecards — baseline daily evidence

Generated: `2026-12-14T08:14:48+00:00`
Data end: `2026-12-11`
Canonical brief: `Reports:Trading-Strategy-Evaluation-Program`

| God | window | return | benchmark | excess | CAGR | Sharpe | MaxDD | verdict |
|---|---|---|---|---|---|---|---|---|
| Neglect/Liquidity God | 2016-01-04 → 2026-12-11 | 650.5% | 18.32% | 632.18% | 20.24% | 1.11 | -63.66% | paper |
| Liquidity-Gated Momentum God | 2016-01-04 → 2026-12-11 | 15.98% | 18.32% | -2.35% | 1.36% | 0.18 | -50.14% | incubate |
| MAI Dual-Momentum God | 2015-06-02 → 2026-12-11 | 75.09% | -67.9% | 142.99% | 4.98% | 0.63 | -20.9% | incubate |

## Reading guardrails

- Basket universes are current constituents only; survivorship bias inflates absolute returns.
- Basket scores use the existing month-end close rebalance convention, not a full intraday execution model.
- Basket position lots are rebalance-to-rebalance allocation windows; basket position episodes chain those lots while the same ticker remains selected, so episodes are the economic entry/exit evidence layer.
- MAI dual-momentum is signal-quality evidence only because MAI index is not directly tradable.
- These are baseline scorecards for comparison and paper prioritization, not real-money promotion decisions.

## Sensitivity notes

### Neglect/Liquidity God
- verdict: `paper`; definition `f368b207bc09828a`
- evidence: total return +650.5% vs benchmark +18.3% over the tested window
- evidence: Sharpe 1.11 under the baseline daily close-to-close engine
- evidence: worth forward paper tracking, not yet promotion-grade because universe and execution caveats are material
- caveat: Current constituents only; delisted names absent. Treat absolute returns as an upper bound until the point-in-time universe layer lands.
- caveat: severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot
- detail: exposure 98.5%; rebalances 87
- `sensitivity:set50_stocks`: return 267.29% vs bench 23.18%, Sharpe 0.77, MaxDD -38.52%, window 2016-01-04 → 2026-12-11

### Liquidity-Gated Momentum God
- verdict: `incubate`; definition `df37464b69caead7`
- evidence: total return +16.0% vs benchmark +18.3% over the tested window
- evidence: Sharpe 0.18 under the baseline daily close-to-close engine
- evidence: primary SET100 test did not beat its benchmark; SET50 sensitivity is positive, so the universe effect must be understood before paper priority is justified
- caveat: Current constituents only; delisted names absent. Treat absolute returns as an upper bound until the point-in-time universe layer lands.
- caveat: severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot
- detail: exposure 98.5%; rebalances 87
- `sensitivity:set50_stocks`: return 117.69% vs bench 23.18%, Sharpe 0.46, MaxDD -39.42%, window 2016-01-04 → 2026-12-11

### MAI Dual-Momentum God
- verdict: `incubate`; definition `61b3224a20e2bf29`
- evidence: total return +75.1% vs benchmark -67.9% over the tested window
- evidence: Sharpe 0.63 under the baseline daily close-to-close engine
- evidence: mild positive historical candidate, but execution proxy unresolved and forward OOS remains the deciding evidence
- caveat: MAI index is not directly tradable. This is signal-quality evidence only until an executable proxy is chosen.
- detail: exposure 24.31%; roundtrips 54; win 42.59%
- `trailing-10y`: return 49.53% vs bench -65.69%, Sharpe 0.55, MaxDD -20.9%, window 2016-12-13 → 2026-12-11
