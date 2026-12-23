# VI-Quant Phase 2 — walk-forward backtest (2026-12-14)

Universe 150 names; fetched 148; scored obs 2548 -> analysed 2548 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 2403 | 17 | 0.088 | 3.2 | 0.084 | +1.5% | +0.8% | +1.4% | +2.3% | +1.4% | -0.2% | +48.2% | +1.8% |
| 6m | 2258 | 16 | 0.086 | 3.7 | 0.079 | +1.8% | +1.4% | +4.3% | +3.4% | +3.7% | +1.8% | +47.9% | +3.7% |
| 12m | 1968 | 14 | 0.120 | 5.3 | 0.118 | +1.8% | -3.2% | -0.0% | +4.0% | +4.3% | +2.5% | +49.7% | +1.4% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| TH | 3m | 2403 | 0.084 | -0.2% | +48.2% |
| TH | 6m | 2258 | 0.079 | +1.8% | +47.9% |
| TH | 12m | 1968 | 0.118 | +2.5% | +49.7% |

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
