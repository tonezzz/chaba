# Advisor backtest — jump-hazard regime variants on full history

Replay of `regime_action()` (shared live/backtest spec) over every hazard CSV row for each advisor variant in advisor_emit.GOLD_VARIANTS, resolved via forecast_resolve daily outcomes at 1d/3d/5d/10d/21d. Close-only level fills (intra-day wicks missed — conservative).

## gold-jump-hazard-regime

### USD leg — 27239 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 1230 | +0.01 | +0.02 | -11.0 | 51.5% | 28.4% | — | -19.9 |
| ACCUMULATE | cold | 3d | 1230 | +0.03 | +0.06 | -9.2 | 52.4% | 45.9% | — | -29.0 |
| ACCUMULATE | cold | 5d | 1230 | +0.02 | +0.11 | -9.7 | 50.9% | 55.9% | — | -34.1 |
| ACCUMULATE | cold | 10d | 1230 | +0.06 | +0.21 | -6.2 | 51.9% | 67.9% | — | -41.1 |
| ACCUMULATE | cold | 21d | 1230 | +0.06 | +0.44 | -5.9 | 49.1% | 75.9% | — | -59.1 |
| DISTRIBUTE | hot_ext | 1d | 896 | +0.01 | +0.02 | -12.9 | 49.1% | — | 20.4% | -17.1 |
| DISTRIBUTE | hot_ext | 3d | 896 | +0.05 | +0.06 | -16.7 | 48.9% | — | 42.0% | -30.5 |
| DISTRIBUTE | hot_ext | 5d | 896 | +0.13 | +0.11 | -24.6 | 48.5% | — | 54.5% | -38.6 |
| DISTRIBUTE | hot_ext | 10d | 896 | +0.26 | +0.21 | -37.7 | 46.5% | — | 69.2% | -42.9 |
| DISTRIBUTE | hot_ext | 21d | 896 | +0.81 | +0.44 | -92.6 | 41.1% | — | 81.8% | -76.0 |
| HOLD | neutral | 1d | 3327 | +0.03 | +0.02 | +0.0 | 44.6% | — | — | — |
| HOLD | neutral | 3d | 3326 | +0.08 | +0.06 | +0.0 | 21.6% | — | — | — |
| HOLD | neutral | 5d | 3324 | +0.14 | +0.11 | +0.0 | 14.5% | — | — | — |
| HOLD | neutral | 10d | 3320 | +0.25 | +0.21 | +0.0 | 11.5% | — | — | — |
| HOLD | neutral | 21d | 3312 | +0.48 | +0.44 | +0.0 | 7.8% | — | — | — |

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 824 | +0.03 | +0.04 | -9.1 | 52.1% | 27.9% | — | -17.4 |
| ACCUMULATE | cold | 3d | 824 | +0.10 | +0.11 | -2.1 | 52.7% | 41.2% | — | -17.8 |
| ACCUMULATE | cold | 5d | 824 | +0.12 | +0.16 | +0.1 | 52.3% | 50.0% | — | -18.4 |
| ACCUMULATE | cold | 10d | 824 | +0.18 | +0.31 | +5.9 | 55.7% | 62.4% | — | -19.6 |
| ACCUMULATE | cold | 21d | 824 | +0.32 | +0.61 | +20.1 | 55.0% | 71.9% | — | -19.7 |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | 26.9% | -23.5 |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | 44.8% | -41.7 |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | 54.3% | -56.6 |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | 68.0% | -68.2 |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | 77.7% | -98.6 |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

## gold-jump-hazard-regime-wide

### USD leg — 27239 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 1230 | +0.01 | +0.02 | -11.0 | 51.5% | 20.3% | — | -14.8 |
| ACCUMULATE | cold | 3d | 1230 | +0.03 | +0.06 | -9.2 | 52.4% | 33.4% | — | -21.4 |
| ACCUMULATE | cold | 5d | 1230 | +0.02 | +0.11 | -9.7 | 50.9% | 42.1% | — | -25.6 |
| ACCUMULATE | cold | 10d | 1230 | +0.06 | +0.21 | -6.2 | 51.9% | 54.4% | — | -33.0 |
| ACCUMULATE | cold | 21d | 1230 | +0.06 | +0.44 | -5.9 | 49.1% | 65.4% | — | -53.0 |
| DISTRIBUTE | hot_ext | 1d | 896 | +0.01 | +0.02 | -12.9 | 49.1% | — | 6.9% | -5.7 |
| DISTRIBUTE | hot_ext | 3d | 896 | +0.05 | +0.06 | -16.7 | 48.9% | — | 20.2% | -12.0 |
| DISTRIBUTE | hot_ext | 5d | 896 | +0.13 | +0.11 | -24.6 | 48.5% | — | 30.3% | -18.8 |
| DISTRIBUTE | hot_ext | 10d | 896 | +0.26 | +0.21 | -37.7 | 46.5% | — | 46.3% | -20.8 |
| DISTRIBUTE | hot_ext | 21d | 896 | +0.81 | +0.44 | -92.6 | 41.1% | — | 64.0% | -45.6 |
| HOLD | neutral | 1d | 3327 | +0.03 | +0.02 | +0.0 | 44.6% | — | — | — |
| HOLD | neutral | 3d | 3326 | +0.08 | +0.06 | +0.0 | 21.6% | — | — | — |
| HOLD | neutral | 5d | 3324 | +0.14 | +0.11 | +0.0 | 14.5% | — | — | — |
| HOLD | neutral | 10d | 3320 | +0.25 | +0.21 | +0.0 | 11.5% | — | — | — |
| HOLD | neutral | 21d | 3312 | +0.48 | +0.44 | +0.0 | 7.8% | — | — | — |

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 824 | +0.03 | +0.04 | -9.1 | 52.1% | 19.4% | — | -13.0 |
| ACCUMULATE | cold | 3d | 824 | +0.10 | +0.11 | -2.1 | 52.7% | 28.5% | — | -14.0 |
| ACCUMULATE | cold | 5d | 824 | +0.12 | +0.16 | +0.1 | 52.3% | 35.1% | — | -14.7 |
| ACCUMULATE | cold | 10d | 824 | +0.18 | +0.31 | +5.9 | 55.7% | 44.8% | — | -17.1 |
| ACCUMULATE | cold | 21d | 824 | +0.32 | +0.61 | +20.1 | 55.0% | 55.8% | — | -21.7 |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | 9.2% | -8.2 |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | 22.4% | -19.1 |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | 32.5% | -29.5 |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | 46.5% | -38.5 |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | 59.8% | -70.5 |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

## gold-jump-hazard-regime-thb

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 824 | +0.03 | +0.04 | -9.1 | 52.1% | 27.9% | — | -17.4 |
| ACCUMULATE | cold | 3d | 824 | +0.10 | +0.11 | -2.1 | 52.7% | 41.2% | — | -17.8 |
| ACCUMULATE | cold | 5d | 824 | +0.12 | +0.16 | +0.1 | 52.3% | 50.0% | — | -18.4 |
| ACCUMULATE | cold | 10d | 824 | +0.18 | +0.31 | +5.9 | 55.7% | 62.4% | — | -19.6 |
| ACCUMULATE | cold | 21d | 824 | +0.32 | +0.61 | +20.1 | 55.0% | 71.9% | — | -19.7 |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | 26.9% | -23.5 |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | 44.8% | -41.7 |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | 54.3% | -56.6 |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | 68.0% | -68.2 |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | 77.7% | -98.6 |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

## gold-jump-hazard-regime-flat

### USD leg — 27239 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 1230 | +0.01 | +0.02 | -11.0 | 51.5% | — | — | — |
| ACCUMULATE | cold | 3d | 1230 | +0.03 | +0.06 | -9.2 | 52.4% | — | — | — |
| ACCUMULATE | cold | 5d | 1230 | +0.02 | +0.11 | -9.7 | 50.9% | — | — | — |
| ACCUMULATE | cold | 10d | 1230 | +0.06 | +0.21 | -6.2 | 51.9% | — | — | — |
| ACCUMULATE | cold | 21d | 1230 | +0.06 | +0.44 | -5.9 | 49.1% | — | — | — |
| DISTRIBUTE | hot_ext | 1d | 896 | +0.01 | +0.02 | -12.9 | 49.1% | — | — | — |
| DISTRIBUTE | hot_ext | 3d | 896 | +0.05 | +0.06 | -16.7 | 48.9% | — | — | — |
| DISTRIBUTE | hot_ext | 5d | 896 | +0.13 | +0.11 | -24.6 | 48.5% | — | — | — |
| DISTRIBUTE | hot_ext | 10d | 896 | +0.26 | +0.21 | -37.7 | 46.5% | — | — | — |
| DISTRIBUTE | hot_ext | 21d | 896 | +0.81 | +0.44 | -92.6 | 41.1% | — | — | — |
| HOLD | neutral | 1d | 3327 | +0.03 | +0.02 | +0.0 | 44.6% | — | — | — |
| HOLD | neutral | 3d | 3326 | +0.08 | +0.06 | +0.0 | 21.6% | — | — | — |
| HOLD | neutral | 5d | 3324 | +0.14 | +0.11 | +0.0 | 14.5% | — | — | — |
| HOLD | neutral | 10d | 3320 | +0.25 | +0.21 | +0.0 | 11.5% | — | — | — |
| HOLD | neutral | 21d | 3312 | +0.48 | +0.44 | +0.0 | 7.8% | — | — | — |

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 824 | +0.03 | +0.04 | -9.1 | 52.1% | — | — | — |
| ACCUMULATE | cold | 3d | 824 | +0.10 | +0.11 | -2.1 | 52.7% | — | — | — |
| ACCUMULATE | cold | 5d | 824 | +0.12 | +0.16 | +0.1 | 52.3% | — | — | — |
| ACCUMULATE | cold | 10d | 824 | +0.18 | +0.31 | +5.9 | 55.7% | — | — | — |
| ACCUMULATE | cold | 21d | 824 | +0.32 | +0.61 | +20.1 | 55.0% | — | — | — |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | — | — |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | — | — |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | — | — |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | — | — |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | — | — |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

Notes: mean dec bp = direction-signed return minus cost (HOLD scores 0 with opportunity cost shown separately in the ledger). Uncond fwd% = all rows that horizon. Level fills count rungs touched by closes inside the horizon window. Ladder bp = weight-normalised edge of filled rungs vs the horizon-end mark (sell: px_fill - end; buy: end - px_fill; bp of start notional, unfilled tranches = 0).
