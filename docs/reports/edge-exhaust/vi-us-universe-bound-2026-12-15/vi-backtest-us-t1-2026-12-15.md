# VI-Quant Phase 2 — walk-forward backtest (2026-12-15)

Universe 89 names; fetched 89; scored obs 1574 -> analysed 1574 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 1485 | 17 | 0.050 | 1.0 | 0.048 | +2.0% | +6.3% | +5.3% | +3.8% | +5.4% | +3.4% | +47.2% | +4.6% |
| 6m | 1396 | 16 | 0.046 | 1.0 | 0.040 | +5.3% | +13.1% | +10.0% | +8.7% | +9.5% | +4.2% | +48.1% | +9.5% |
| 12m | 1218 | 14 | 0.041 | 0.8 | 0.044 | +14.6% | +22.0% | +22.2% | +20.1% | +19.5% | +5.0% | +47.4% | +20.2% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| US | 3m | 1485 | 0.048 | +3.4% | +47.2% |
| US | 6m | 1396 | 0.040 | +4.2% | +48.1% |
| US | 12m | 1218 | 0.044 | +5.0% | +47.4% |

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
