# Wave 1 strategy scorecards — baseline daily evidence

Generated: `2026-12-15T15:19:35+00:00`
Data end: `2026-12-14`
Canonical brief: `Reports:Trading-Strategy-Evaluation-Program`

| God | window | return | benchmark | excess | CAGR | Sharpe | MaxDD | verdict | verification |
|---|---|---|---|---|---|---|---|---|---|
| MAI Dual-Momentum God | 2015-06-02 → 2026-12-14 | 75.09% | -67.94% | 143.03% | 4.98% | 0.63 | -20.9% | incubate | insample-only |
| SET Sector Momentum 12m + Regime Gate | 2007-01-31 → 2026-12-11 | 358.3% | 112.08% | 246.22% | 7.97% | 0.55 | -44.07% | incubate | verified |

## Reading guardrails

- Basket universes are current constituents only; survivorship bias inflates absolute returns.
- Basket scores use the existing month-end close rebalance convention, not a full intraday execution model.
- Basket position lots are rebalance-to-rebalance allocation windows; basket position episodes chain those lots while the same ticker remains selected, so episodes are the economic entry/exit evidence layer.
- MAI dual-momentum is signal-quality evidence only because MAI index is not directly tradable.
- These are baseline scorecards for comparison and paper prioritization, not real-money promotion decisions.

## Sensitivity notes

### MAI Dual-Momentum God
- verdict: `incubate`; verification: `insample-only`; definition `61b3224a20e2bf29`
- holdout: registered `2026-12-14`, holdout `—` → `—`
- verification: no closed pre-registration window and no frozen holdout; result is in-sample only
- evidence: total return +75.1% vs benchmark -67.9% over the tested window
- evidence: Sharpe 0.63 under the baseline daily close-to-close engine
- evidence: mild positive historical candidate, but execution proxy unresolved and forward OOS remains the deciding evidence
- caveat: MAI index is not directly tradable. This is signal-quality evidence only until an executable proxy is chosen.
- detail: exposure 24.31%; roundtrips 54; win 42.59%
- `trailing-10y`: return 49.53% vs bench -65.66%, Sharpe 0.55, MaxDD -20.9%, window 2016-12-14 → 2026-12-14

### SET Sector Momentum 12m + Regime Gate
- verdict: `incubate`; verification: `verified`; definition `cdfb38eb186a7ca4`
- holdout: registered `2026-12-14`, holdout `2026-12-14` → `2027-03-31`
- verification: evaluation window ends 2026-12-11, before registry registration 2026-12-14
- verification: frozen holdout window declared: 2026-12-14 -> 2027-03-31
- verification: scorecard window does not yet cover holdout end 2027-03-31
- evidence: total return +358.3% vs benchmark +112.1% over the tested window
- evidence: Sharpe 0.55 under the baseline daily close-to-close engine
- evidence: weak-positive sector momentum conditioned on SET regime; mark-only sector-level evidence, gate selected in-sample, forward OOS accumulating via set-sector-paper
- caveat: regime6m gate and variant were selected on the same 2007->2026 window; in-sample selection bias applies
- detail: exposure 57.32%
