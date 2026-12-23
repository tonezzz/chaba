# VI-Quant Phase 2 — walk-forward backtest (2026-12-15)

Universe 1276 names; fetched 1276; scored obs 22353 -> analysed 22353 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 21068 | 17 | -0.004 | -0.2 | -0.013 | +8.5% | +4.7% | +4.0% | +3.6% | +4.3% | -4.2% | +45.4% | +5.1% |
| 6m | 19765 | 16 | -0.016 | -0.8 | -0.023 | +18.2% | +10.2% | +8.4% | +8.2% | +8.8% | -9.3% | +43.0% | +10.9% |
| 12m | 17199 | 14 | -0.035 | -2.2 | -0.037 | +44.4% | +20.7% | +17.1% | +16.2% | +18.4% | -26.0% | +38.7% | +24.1% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| US | 3m | 21068 | -0.013 | -4.2% | +45.4% |
| US | 6m | 19765 | -0.023 | -9.3% | +43.0% |
| US | 12m | 17199 | -0.037 | -26.0% | +38.7% |

## Layer-2 entry-trigger backtest (gated names)

(skipped)

## Biases & caveats

- Survivorship: universe = today's liquid names; delisted losers absent -> returns inflated.
- Yahoo timeseries values are as-currently-reported (restatements leak into 'historical' PIT).
- ~5y fundamentals depth caps cohorts; early score dates have thin history metrics.
- Local-currency returns; THB/USD FX ignored in pooled stats.
- No transaction costs, no slippage; suspensions appear as stale-price gaps.
- Insider ownership is current-only -> owner component uses PIT dividend metrics only (weaker than Phase-0 score).
- Forward-return windows overlap across quarterly score dates -> per-date t-stats are optimistic; treat quintile spreads + per-date Spearman distribution as primary.
