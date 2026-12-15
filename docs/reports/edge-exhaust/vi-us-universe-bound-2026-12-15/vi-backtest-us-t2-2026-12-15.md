# VI-Quant Phase 2 — walk-forward backtest (2026-12-15)

Universe 521 names; fetched 521; scored obs 9089 -> analysed 9089 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 8559 | 17 | -0.012 | -0.4 | -0.020 | +10.0% | +4.5% | +4.1% | +3.6% | +4.4% | -5.6% | +44.1% | +5.4% |
| 6m | 8035 | 16 | -0.025 | -1.0 | -0.033 | +20.5% | +9.5% | +8.5% | +8.2% | +8.9% | -11.6% | +41.5% | +11.3% |
| 12m | 6987 | 14 | -0.055 | -2.2 | -0.058 | +59.0% | +18.6% | +16.4% | +17.5% | +19.2% | -39.8% | +33.8% | +27.7% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| US | 3m | 8559 | -0.020 | -5.6% | +44.1% |
| US | 6m | 8035 | -0.033 | -11.6% | +41.5% |
| US | 12m | 6987 | -0.058 | -39.8% | +33.8% |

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
