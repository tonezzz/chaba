# VI-Quant Phase 2 — walk-forward backtest (2026-12-13)

Universe 169 names; fetched 168; scored obs 2951 -> analysed 2951 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 2784 | 17 | 0.083 | 2.8 | 0.077 | +1.7% | +4.1% | +2.6% | +3.7% | +4.5% | +2.8% | +49.9% | +3.3% |
| 6m | 2617 | 16 | 0.082 | 3.5 | 0.075 | +3.5% | +8.1% | +6.2% | +6.8% | +8.9% | +5.4% | +50.6% | +6.9% |
| 12m | 2283 | 14 | 0.073 | 2.8 | 0.069 | +8.0% | +12.9% | +11.4% | +13.4% | +14.8% | +6.9% | +49.5% | +12.3% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| TH | 3m | 1299 | 0.126 | +1.8% | +54.3% |
| TH | 6m | 1221 | 0.137 | +5.5% | +53.9% |
| TH | 12m | 1065 | 0.169 | +8.8% | +56.4% |
| US | 3m | 1485 | 0.048 | +3.4% | +47.2% |
| US | 6m | 1396 | 0.040 | +4.2% | +48.1% |
| US | 12m | 1218 | 0.044 | +5.0% | +47.4% |

## Layer-2 entry-trigger backtest (gated names)

| Sym | trades | mean ret | median | win% | strategy | B&H same span | exposure |
|---|---|---|---|---|---|---|---|
| BBL.BK | 7 | +0.8% | -0.7% | +28.6% | +5.3% | +92.8% | +7.0% |
| TOP.BK | 10 | -1.5% | -2.6% | +20.0% | -15.4% | +40.7% | +3.5% |
| RCL.BK | 9 | -0.1% | -0.8% | +44.4% | -2.6% | +17.4% | +9.1% |
| SPALI.BK | 5 | -0.5% | -0.5% | +20.0% | -2.5% | +25.3% | +3.2% |
| SIRI.BK | 8 | -0.4% | -1.7% | +25.0% | -3.7% | +198.5% | +7.4% |
| AEONTS.BK | 3 | +2.6% | -1.0% | +33.3% | +7.6% | +8.7% | +88.2% |

Entry = VI+ crosses above VI- with close>200d SMA and ADX in [20,25]; exit = opposite VI cross or 252 trading days. Strategy = compounded trade returns; B&H = adjclose over first-entry..last-exit span.

## Biases & caveats

- Survivorship: universe = today's liquid names; delisted losers absent -> returns inflated.
- Yahoo timeseries values are as-currently-reported (restatements leak into 'historical' PIT).
- ~5y fundamentals depth caps cohorts; early score dates have thin history metrics.
- Local-currency returns; THB/USD FX ignored in pooled stats.
- No transaction costs, no slippage; suspensions appear as stale-price gaps.
- Insider ownership is current-only -> owner component uses PIT dividend metrics only (weaker than Phase-0 score).
- Forward-return windows overlap across quarterly score dates -> per-date t-stats are optimistic; treat quintile spreads + per-date Spearman distribution as primary.
