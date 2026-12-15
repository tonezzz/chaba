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

## gold-jump-hazard-regime-bearveto

### USD leg — 27239 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 980 | +0.03 | +0.02 | -8.8 | 52.4% | 26.3% | — | -16.8 |
| ACCUMULATE | cold | 3d | 980 | +0.06 | +0.06 | -6.3 | 54.3% | 43.4% | — | -26.2 |
| ACCUMULATE | cold | 5d | 980 | +0.05 | +0.11 | -6.6 | 52.7% | 53.2% | — | -30.9 |
| ACCUMULATE | cold | 10d | 980 | +0.03 | +0.21 | -9.5 | 51.3% | 65.8% | — | -44.1 |
| ACCUMULATE | cold | 21d | 980 | -0.01 | +0.44 | -13.2 | 49.0% | 74.8% | — | -60.7 |
| DISTRIBUTE | hot_ext | 1d | 896 | +0.01 | +0.02 | -12.9 | 49.1% | — | 20.4% | -17.1 |
| DISTRIBUTE | hot_ext | 3d | 896 | +0.05 | +0.06 | -16.7 | 48.9% | — | 42.0% | -30.5 |
| DISTRIBUTE | hot_ext | 5d | 896 | +0.13 | +0.11 | -24.6 | 48.5% | — | 54.5% | -38.6 |
| DISTRIBUTE | hot_ext | 10d | 896 | +0.26 | +0.21 | -37.7 | 46.5% | — | 69.2% | -42.9 |
| DISTRIBUTE | hot_ext | 21d | 896 | +0.81 | +0.44 | -92.6 | 41.1% | — | 81.8% | -76.0 |
| HOLD | cold_bear>=0.9 | 1d | 250 | -0.08 | +0.02 | +0.0 | 30.0% | — | — | — |
| HOLD | cold_bear>=0.9 | 3d | 250 | -0.09 | +0.06 | +0.0 | 18.8% | — | — | — |
| HOLD | cold_bear>=0.9 | 5d | 250 | -0.10 | +0.11 | +0.0 | 12.4% | — | — | — |
| HOLD | cold_bear>=0.9 | 10d | 250 | +0.19 | +0.21 | +0.0 | 12.4% | — | — | — |
| HOLD | cold_bear>=0.9 | 21d | 250 | +0.35 | +0.44 | +0.0 | 6.4% | — | — | — |
| HOLD | neutral | 1d | 3327 | +0.03 | +0.02 | +0.0 | 44.6% | — | — | — |
| HOLD | neutral | 3d | 3326 | +0.08 | +0.06 | +0.0 | 21.6% | — | — | — |
| HOLD | neutral | 5d | 3324 | +0.14 | +0.11 | +0.0 | 14.5% | — | — | — |
| HOLD | neutral | 10d | 3320 | +0.25 | +0.21 | +0.0 | 11.5% | — | — | — |
| HOLD | neutral | 21d | 3312 | +0.48 | +0.44 | +0.0 | 7.8% | — | — | — |

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 685 | +0.04 | +0.04 | -7.8 | 52.8% | 26.0% | — | -14.7 |
| ACCUMULATE | cold | 3d | 685 | +0.12 | +0.11 | -0.0 | 54.7% | 38.6% | — | -14.4 |
| ACCUMULATE | cold | 5d | 685 | +0.15 | +0.16 | +2.6 | 54.3% | 47.2% | — | -14.9 |
| ACCUMULATE | cold | 10d | 685 | +0.25 | +0.31 | +13.0 | 57.4% | 59.4% | — | -13.1 |
| ACCUMULATE | cold | 21d | 685 | +0.41 | +0.61 | +29.2 | 57.4% | 69.7% | — | -8.3 |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | 26.9% | -23.5 |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | 44.8% | -41.7 |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | 54.3% | -56.6 |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | 68.0% | -68.2 |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | 77.7% | -98.6 |
| HOLD | cold_bear>=0.9 | 1d | 139 | -0.04 | +0.04 | +0.0 | 26.6% | — | — | — |
| HOLD | cold_bear>=0.9 | 3d | 139 | -0.00 | +0.11 | +0.0 | 18.7% | — | — | — |
| HOLD | cold_bear>=0.9 | 5d | 139 | -0.01 | +0.16 | +0.0 | 15.1% | — | — | — |
| HOLD | cold_bear>=0.9 | 10d | 139 | -0.17 | +0.31 | +0.0 | 10.1% | — | — | — |
| HOLD | cold_bear>=0.9 | 21d | 139 | -0.13 | +0.61 | +0.0 | 7.9% | — | — | — |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

## gold-jump-hazard-regime-beargate

### USD leg — 27239 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 170 | +0.05 | +0.02 | -6.7 | 53.5% | 24.9% | — | -13.3 |
| ACCUMULATE | cold | 3d | 170 | +0.06 | +0.06 | -6.5 | 54.7% | 42.4% | — | -19.4 |
| ACCUMULATE | cold | 5d | 170 | -0.02 | +0.11 | -13.9 | 48.2% | 55.3% | — | -26.8 |
| ACCUMULATE | cold | 10d | 170 | -0.06 | +0.21 | -17.7 | 52.4% | 67.8% | — | -33.8 |
| ACCUMULATE | cold | 21d | 170 | +0.04 | +0.44 | -8.3 | 43.5% | 74.7% | — | -54.8 |
| DISTRIBUTE | hot_ext | 1d | 896 | +0.01 | +0.02 | -12.9 | 49.1% | — | 20.4% | -17.1 |
| DISTRIBUTE | hot_ext | 3d | 896 | +0.05 | +0.06 | -16.7 | 48.9% | — | 42.0% | -30.5 |
| DISTRIBUTE | hot_ext | 5d | 896 | +0.13 | +0.11 | -24.6 | 48.5% | — | 54.5% | -38.6 |
| DISTRIBUTE | hot_ext | 10d | 896 | +0.26 | +0.21 | -37.7 | 46.5% | — | 69.2% | -42.9 |
| DISTRIBUTE | hot_ext | 21d | 896 | +0.81 | +0.44 | -92.6 | 41.1% | — | 81.8% | -76.0 |
| HOLD | cold_bear>=0.5 | 1d | 1060 | +0.00 | +0.02 | +0.0 | 39.6% | — | — | — |
| HOLD | cold_bear>=0.5 | 3d | 1060 | +0.02 | +0.06 | +0.0 | 22.0% | — | — | — |
| HOLD | cold_bear>=0.5 | 5d | 1060 | +0.03 | +0.11 | +0.0 | 14.7% | — | — | — |
| HOLD | cold_bear>=0.5 | 10d | 1060 | +0.08 | +0.21 | +0.0 | 9.8% | — | — | — |
| HOLD | cold_bear>=0.5 | 21d | 1060 | +0.06 | +0.44 | +0.0 | 7.2% | — | — | — |
| HOLD | neutral | 1d | 3327 | +0.03 | +0.02 | +0.0 | 44.6% | — | — | — |
| HOLD | neutral | 3d | 3326 | +0.08 | +0.06 | +0.0 | 21.6% | — | — | — |
| HOLD | neutral | 5d | 3324 | +0.14 | +0.11 | +0.0 | 14.5% | — | — | — |
| HOLD | neutral | 10d | 3320 | +0.25 | +0.21 | +0.0 | 11.5% | — | — | — |
| HOLD | neutral | 21d | 3312 | +0.48 | +0.44 | +0.0 | 7.8% | — | — | — |

### THB leg — 17534 resolved cells

| action | regime | horizon | n | mean fwd% | uncond fwd% | mean dec bp | hit% | buy-fill% | sell-fill% | ladder bp |
|---|---|---|---|---|---|---|---|---|---|---|
| ACCUMULATE | cold | 1d | 175 | +0.10 | +0.04 | -2.1 | 53.1% | 24.0% | — | -10.9 |
| ACCUMULATE | cold | 3d | 175 | +0.21 | +0.11 | +8.5 | 58.3% | 35.0% | — | -10.3 |
| ACCUMULATE | cold | 5d | 175 | +0.22 | +0.16 | +9.8 | 60.6% | 43.6% | — | -12.9 |
| ACCUMULATE | cold | 10d | 175 | +0.32 | +0.31 | +20.1 | 61.1% | 52.4% | — | -16.6 |
| ACCUMULATE | cold | 21d | 175 | +0.41 | +0.61 | +29.0 | 60.0% | 66.9% | — | -11.1 |
| DISTRIBUTE | hot_ext | 1d | 520 | +0.07 | +0.04 | -19.5 | 44.6% | — | 26.9% | -23.5 |
| DISTRIBUTE | hot_ext | 3d | 520 | +0.18 | +0.11 | -29.7 | 43.5% | — | 44.8% | -41.7 |
| DISTRIBUTE | hot_ext | 5d | 520 | +0.29 | +0.16 | -41.5 | 45.4% | — | 54.3% | -56.6 |
| DISTRIBUTE | hot_ext | 10d | 520 | +0.50 | +0.31 | -62.0 | 46.9% | — | 68.0% | -68.2 |
| DISTRIBUTE | hot_ext | 21d | 520 | +0.96 | +0.61 | -107.6 | 44.8% | — | 77.7% | -98.6 |
| HOLD | cold_bear>=0.5 | 1d | 649 | +0.01 | +0.04 | +0.0 | 39.8% | — | — | — |
| HOLD | cold_bear>=0.5 | 3d | 649 | +0.07 | +0.11 | +0.0 | 27.9% | — | — | — |
| HOLD | cold_bear>=0.5 | 5d | 649 | +0.09 | +0.16 | +0.0 | 22.5% | — | — | — |
| HOLD | cold_bear>=0.5 | 10d | 649 | +0.14 | +0.31 | +0.0 | 13.6% | — | — | — |
| HOLD | cold_bear>=0.5 | 21d | 649 | +0.30 | +0.61 | +0.0 | 10.5% | — | — | — |
| HOLD | neutral | 1d | 2168 | +0.04 | +0.04 | +0.0 | 35.6% | — | — | — |
| HOLD | neutral | 3d | 2167 | +0.09 | +0.11 | +0.0 | 23.3% | — | — | — |
| HOLD | neutral | 5d | 2165 | +0.15 | +0.16 | +0.0 | 18.7% | — | — | — |
| HOLD | neutral | 10d | 2161 | +0.32 | +0.31 | +0.0 | 12.5% | — | — | — |
| HOLD | neutral | 21d | 2153 | +0.64 | +0.61 | +0.0 | 9.6% | — | — | — |

Notes: mean dec bp = direction-signed return minus cost (HOLD scores 0 with opportunity cost shown separately in the ledger). Uncond fwd% = all rows that horizon. Level fills count rungs touched by closes inside the horizon window. Ladder bp = weight-normalised edge of filled rungs vs the horizon-end mark (sell: px_fill - end; buy: end - px_fill; bp of start notional, unfilled tranches = 0).
