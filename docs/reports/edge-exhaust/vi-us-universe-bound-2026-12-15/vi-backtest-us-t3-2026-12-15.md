# VI-Quant Phase 2 — walk-forward backtest (2026-12-15)

Universe 920 names; fetched 920; scored obs 16108 -> analysed 16108 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 15179 | 17 | -0.002 | -0.1 | -0.011 | +8.3% | +4.4% | +3.9% | +3.6% | +4.5% | -3.9% | +45.6% | +5.0% |
| 6m | 14256 | 16 | -0.019 | -0.9 | -0.026 | +18.0% | +9.7% | +8.2% | +8.0% | +9.1% | -9.0% | +42.8% | +10.7% |
| 12m | 12410 | 14 | -0.042 | -2.5 | -0.045 | +47.3% | +19.6% | +16.4% | +16.5% | +18.8% | -28.5% | +38.4% | +24.6% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| US | 3m | 15179 | -0.011 | -3.9% | +45.6% |
| US | 6m | 14256 | -0.026 | -9.0% | +42.8% |
| US | 12m | 12410 | -0.045 | -28.5% | +38.4% |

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
