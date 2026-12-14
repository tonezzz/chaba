# VI-Quant Phase 2 — walk-forward backtest (2026-12-13) — scorer v2

Universe 169 names; fetched 168; scored obs 2951 -> analysed 2951 (score x date x horizon).

Point-in-time: annual fundamentals usable only after a 150-day publication lag; percentile ranks within score-date x region; forward returns on adjclose (total return). See scripts/vi-backtest.py docstring for full method + biases.

## Per-horizon results

| Horizon | n | dates | Spearman(mean/date) | t | pooled | Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3m | 2784 | 17 | 0.084 | 2.9 | 0.078 | +1.8% | +4.1% | +2.6% | +3.6% | +4.5% | +2.7% | +49.9% | +3.3% |
| 6m | 2617 | 16 | 0.083 | 3.4 | 0.076 | +3.4% | +8.5% | +6.0% | +7.1% | +8.5% | +5.1% | +50.0% | +6.8% |
| 12m | 2283 | 14 | 0.072 | 2.8 | 0.069 | +7.9% | +13.6% | +10.9% | +13.9% | +14.2% | +6.3% | +48.9% | +12.2% |

## Region splits (pooled Spearman / Q5-Q1 spread / hit%)

| Region | Horizon | n | pooled ρ | Q5-Q1 | hit% |
|---|---|---|---|---|---|
| TH | 3m | 1299 | 0.128 | +2.1% | +55.9% |
| TH | 6m | 1221 | 0.141 | +6.2% | +56.0% |
| TH | 12m | 1065 | 0.171 | +8.6% | +57.4% |
| US | 3m | 1485 | 0.046 | +3.3% | +48.2% |
| US | 6m | 1396 | 0.039 | +4.4% | +49.2% |
| US | 12m | 1218 | 0.041 | +3.9% | +46.5% |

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
