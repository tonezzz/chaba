# Stress-episode replay — 2026-12-24

Catalog: `stress-episode-catalog/v1 (stress-episodes)` (frozen 2026-12-24). Card trading-stress-puzzle-replay-suite.

Per tape x episode: net return, maxDD, turnover, regime-label flips (whipsaw; `exposure_flips` is the fallback when the tape carries no regime column), and Pearson correlation of tape returns to the episode's primary benchmark inside the window.

## ledger_liquidity-gated-momentum_set100_stocks

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -30.277 | -38.225 | 200.0 | None | 0 | 0.248 (n=59) |
| bear-2022 | ok | -6.209 | -16.932 | 740.0 | None | 0 | 0.294 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -17.789 | -34.834 | 360.0 | None | 0 | 0.889 (n=86) |
| set-2024-25-political | ok | -1.369 | -34.746 | 800.0 | None | 0 | 0.808 (n=283) |

## ledger_liquidity-gated-momentum_set50_stocks

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -26.184 | -37.278 | 200.0 | None | 0 | 0.28 (n=59) |
| bear-2022 | ok | 3.846 | -12.62 | 600.0 | None | 0 | 0.277 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -23.452 | -35.116 | 260.0 | None | 0 | 0.919 (n=86) |
| set-2024-25-political | ok | 7.42 | -28.973 | 600.0 | None | 0 | 0.812 (n=283) |

## ledger_mai-dual-momentum

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.776 | -14.759 | None | None | 1 | 0.202 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -4.848 | -5.194 | None | None | 14 | 0.074 (n=283) |

## ledger_neglect-liquidity_set100_stocks

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -1.834 | -35.685 | 20.0 | None | 0 | 0.311 (n=59) |
| bear-2022 | ok | 42.459 | -7.805 | 60.0 | None | 0 | 0.233 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 16.471 | -33.703 | 20.0 | None | 0 | 0.811 (n=86) |
| set-2024-25-political | ok | 1.778 | -29.463 | 180.0 | None | 0 | 0.766 (n=283) |

## ledger_neglect-liquidity_set50_stocks

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -17.081 | -38.523 | 20.0 | None | 0 | 0.292 (n=59) |
| bear-2022 | ok | 8.883 | -10.074 | 60.0 | None | 0 | 0.15 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -18.835 | -36.987 | 40.0 | None | 0 | 0.942 (n=86) |
| set-2024-25-political | ok | 18.797 | -29.896 | 120.0 | None | 0 | 0.781 (n=283) |

## mai-dual-momentum-sma200-entry/ledger_mai-dual-momentum-sma200-entry

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.776 | -14.759 | None | None | 1 | 0.202 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## mean-reversion/ledger_mr-z-long-h

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -12.766 | -32.558 | 300.7 | None | 1 | 0.341 (n=59) |
| bear-2022 | ok | 1.128 | -6.265 | 618.85 | None | 7 | 0.174 (n=233) |
| china-deval-2015 | ok | -0.787 | -1.475 | 89.55 | None | 0 | -0.138 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -14.306 | -31.663 | 259.74 | None | 1 | 0.892 (n=86) |
| set-2024-25-political | ok | -18.833 | -30.038 | 834.22 | None | 1 | 0.704 (n=283) |

## mean-reversion/ledger_mr-z-long

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -12.485 | -38.05 | 269.54 | None | 0 | 0.315 (n=59) |
| bear-2022 | ok | -17.735 | -22.61 | 1501.64 | None | 0 | 0.247 (n=233) |
| china-deval-2015 | ok | -0.592 | -7.942 | 361.12 | None | 0 | 0.067 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -15.92 | -36.639 | 322.13 | None | 0 | 0.899 (n=86) |
| set-2024-25-political | ok | -16.022 | -37.058 | 1421.22 | None | 0 | 0.757 (n=283) |

## mean-reversion/ledger_mr-z-sym-h

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -11.589 | -31.704 | 349.39 | None | 1 | 0.347 (n=59) |
| bear-2022 | ok | 8.331 | -5.3 | 965.6 | None | 3 | 0.105 (n=233) |
| china-deval-2015 | ok | -0.294 | -2.304 | 177.58 | None | 0 | 0.087 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -13.444 | -30.876 | 279.05 | None | 1 | 0.892 (n=86) |
| set-2024-25-political | ok | -18.834 | -29.429 | 1153.01 | None | 1 | 0.631 (n=283) |

## mean-reversion/ledger_mr-z-sym-w63

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -10.72 | -36.085 | 239.74 | None | 0 | 0.308 (n=59) |
| bear-2022 | ok | 7.323 | -7.956 | 1781.88 | None | 0 | 0.074 (n=233) |
| china-deval-2015 | ok | 0.732 | -6.222 | 441.97 | None | 0 | 0.323 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -24.009 | -35.729 | 391.93 | None | 0 | 0.785 (n=86) |
| set-2024-25-political | ok | -24.475 | -31.641 | 1670.1 | None | 0 | 0.405 (n=283) |

## mean-reversion/ledger_mr-z-sym

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.778 | -28.753 | 446.72 | None | 0 | 0.322 (n=59) |
| bear-2022 | ok | 8.325 | -7.345 | 1860.96 | None | 0 | 0.078 (n=233) |
| china-deval-2015 | ok | -4.653 | -9.78 | 378.68 | None | 0 | 0.141 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -18.095 | -28.551 | 472.32 | None | 0 | 0.793 (n=86) |
| set-2024-25-political | ok | -24.317 | -34.025 | 1643.95 | None | 0 | 0.383 (n=283) |

## sector-mom12/ledger_sector_basket_daily

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=59) |
| bear-2022 | ok | -10.535 | -11.189 | 365.71 | 11 | 2 | 0.255 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=138) |
| set-2014-coup | ok | 13.467 | -3.354 | 393.33 | 7 | 3 | 0.331 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=86) |
| set-2024-25-political | ok | -6.825 | -11.161 | 420.0 | 11 | 3 | 0.35 (n=283) |

## sector-mom12/ledger_sector_bop-mom12-regime6m_20261215

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=3) |
| bear-2022 | ok | -2.484 | -5.34 | 360.0 | 2 | 2 | 0.295 (n=12) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=7) |
| set-2014-coup | ok | 17.357 | -0.15 | 380.0 | 3 | 3 | -0.107 (n=9) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=5) |
| set-2024-25-political | ok | -9.779 | -9.779 | 420.0 | 3 | 3 | -0.277 (n=14) |

## total-return-2026-12-15/pit-scorecard-rawbreaks/ledger_neglect-liquidity_pit_set100

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -5.626 | -38.901 | 40.0 | None | 0 | 0.313 (n=59) |
| bear-2022 | ok | -13.21 | -20.475 | 300.0 | None | 0 | 0.224 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 2.386 | -35.559 | 60.0 | None | 0 | 0.873 (n=86) |
| set-2024-25-political | ok | -13.349 | -40.145 | 280.0 | None | 0 | 0.779 (n=283) |

## total-return-2026-12-15/pit-scorecard-rawbreaks/ledger_neglect-liquidity_pit_set50

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -12.952 | -33.474 | 40.0 | None | 0 | 0.359 (n=59) |
| bear-2022 | ok | 7.456 | -7.243 | 240.0 | None | 0 | 0.168 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -11.242 | -30.366 | 60.0 | None | 0 | 0.931 (n=86) |
| set-2024-25-political | ok | -14.414 | -43.312 | 180.0 | None | 0 | 0.815 (n=283) |

## total-return-2026-12-15/pit-scorecard-tr/ledger_neglect-liquidity_pit_set100

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -4.134 | -38.103 | 40.0 | None | 0 | 0.306 (n=59) |
| bear-2022 | ok | -4.944 | -15.072 | 300.0 | None | 0 | 0.191 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 4.273 | -34.717 | 60.0 | None | 0 | 0.872 (n=86) |
| set-2024-25-political | ok | -7.795 | -37.632 | 280.0 | None | 0 | 0.787 (n=283) |

## total-return-2026-12-15/pit-scorecard-tr/ledger_neglect-liquidity_pit_set50

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -11.456 | -32.938 | 40.0 | None | 0 | 0.357 (n=59) |
| bear-2022 | ok | 12.122 | -7.126 | 240.0 | None | 0 | 0.179 (n=233) |
| china-deval-2015 | ok | -0.15 | -0.15 | 100.0 | None | 0 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -9.716 | -29.805 | 60.0 | None | 0 | 0.931 (n=86) |
| set-2024-25-political | ok | -8.945 | -41.375 | 180.0 | None | 0 | 0.819 (n=283) |

## total-return-2026-12-15/wave1-scorecard-tr/ledger_mai-dual-momentum

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.776 | -14.759 | None | None | 1 | 0.202 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -4.848 | -5.194 | None | None | 14 | 0.074 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n120-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -10.116 | -10.116 | None | None | 9 | 0.132 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -1.206 | -4.398 | None | None | 6 | 0.177 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n120-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -11.142 | -11.142 | None | None | 9 | 0.09 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -2.991 | -6.126 | None | None | 6 | 0.188 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n120-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -11.114 | -11.114 | None | None | 7 | 0.101 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -1.385 | -6.973 | None | None | 3 | 0.253 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n55-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -9.913 | -12.139 | None | None | 10 | 0.164 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -1.742 | -3.044 | None | None | 2 | 0.099 (n=86) |
| set-2024-25-political | ok | 4.99 | -4.402 | None | None | 6 | 0.27 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n55-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -11.889 | -14.065 | None | None | 10 | 0.125 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -3.15 | -4.433 | None | None | 2 | 0.116 (n=86) |
| set-2024-25-political | ok | 3.093 | -5.295 | None | None | 6 | 0.278 (n=283) |

## trendline-phase1/ledger_trend-donchian_basket-ew_n55-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -11.861 | -14.038 | None | None | 8 | 0.134 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -6.328 | -7.569 | None | None | 2 | 0.161 (n=86) |
| set-2024-25-political | ok | 4.799 | -6.289 | None | None | 3 | 0.325 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n120-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.493 | -12.734 | None | None | 3 | 0.014 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n120-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 4.303 | -11.192 | None | None | 3 | 0.008 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n120-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.245 | -18.47 | None | None | 3 | 0.111 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n55-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.744 | -13.292 | None | None | 5 | 0.001 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.769 | -7.766 | None | None | 4 | 0.137 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n55-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 8.491 | -11.761 | None | None | 5 | 0.021 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.433 | -7.434 | None | None | 6 | 0.08 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-mai_n55-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.01 | -18.992 | None | None | 5 | 0.092 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.927 | -7.922 | None | None | 4 | 0.135 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n120-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.725 | -5.141 | None | None | 1 | 0.121 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 1.375 | -5.528 | None | None | 3 | 0.306 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n120-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.968 | -3.168 | None | None | 3 | 0.017 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -0.048 | -4.51 | None | None | 6 | 0.225 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n120-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.725 | -5.141 | None | None | 1 | 0.121 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.032 | -4.916 | None | None | 3 | 0.303 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n55-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.701 | -8.387 | None | None | 4 | 0.144 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -1.552 | -7.735 | None | None | 2 | 0.215 (n=86) |
| set-2024-25-political | ok | 12.019 | -4.972 | None | None | 3 | 0.453 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n55-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.02 | -5.577 | None | None | 6 | 0.044 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -1.551 | -7.735 | None | None | 2 | 0.215 (n=86) |
| set-2024-25-political | ok | 10.447 | -3.804 | None | None | 6 | 0.403 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set100_n55-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.001 | -7.713 | None | None | 4 | 0.141 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.085 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -2.346 | -8.479 | None | None | 2 | 0.245 (n=86) |
| set-2024-25-political | ok | 12.744 | -4.357 | None | None | 3 | 0.451 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n120-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.817 | -5.803 | None | None | 3 | 0.13 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 1.835 | -5.364 | None | None | 3 | 0.3 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n120-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.802 | -3.765 | None | None | 5 | 0.035 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.614 | -4.51 | None | None | 4 | 0.229 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n120-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.817 | -5.803 | None | None | 3 | 0.13 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.365 | -4.871 | None | None | 3 | 0.3 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n55-atr-trail-3

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -5.047 | -8.253 | None | None | 4 | 0.129 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.086 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -0.971 | -7.948 | None | None | 2 | 0.217 (n=86) |
| set-2024-25-political | ok | 12.523 | -4.801 | None | None | 3 | 0.449 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n55-donchian-low-10

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.181 | -5.428 | None | None | 6 | 0.036 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.086 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -0.971 | -7.948 | None | None | 2 | 0.217 (n=86) |
| set-2024-25-political | ok | 13.384 | -3.797 | None | None | 4 | 0.406 (n=283) |

## trendline-phase1/ledger_trend-donchian_idx-set50_n55-donchian-low-20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.251 | -7.484 | None | None | 4 | 0.127 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.086 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -2.059 | -8.959 | None | None | 2 | 0.246 (n=86) |
| set-2024-25-political | ok | 13.109 | -4.305 | None | None | 3 | 0.449 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_basket-ew_L20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -0.15 | -0.15 | None | None | 1 | 0.023 (n=59) |
| bear-2022 | ok | -9.263 | -13.699 | None | None | 18 | 0.205 (n=233) |
| china-deval-2015 | ok | -5.04 | -5.565 | None | None | 3 | 0.299 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 1.001 | -3.044 | None | None | 4 | 0.165 (n=86) |
| set-2024-25-political | ok | -8.577 | -10.904 | None | None | 16 | 0.325 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_basket-ew_L60

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -3.278 | -9.163 | None | None | 7 | 0.195 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -4.963 | -4.963 | None | None | 2 | 0.125 (n=86) |
| set-2024-25-political | ok | -1.213 | -5.119 | None | None | 4 | 0.166 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-mai_L20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 3.116 | -4.681 | None | None | 3 | 0.127 (n=59) |
| bear-2022 | ok | -5.15 | -19.308 | None | None | 15 | -0.007 (n=233) |
| china-deval-2015 | ok | -1.055 | -2.306 | None | None | 2 | 0.037 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 11.284 | -4.141 | None | None | 5 | 0.263 (n=86) |
| set-2024-25-political | ok | 2.56 | -8.344 | None | None | 8 | 0.289 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-mai_L60

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -6.455 | -20.352 | None | None | 7 | 0.116 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -1.613 | -1.75 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -3.908 | -4.149 | None | None | 3 | 0.169 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-set100_L20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 5.25 | -3.42 | None | None | 1 | 0.053 (n=59) |
| bear-2022 | ok | -7.607 | -8.678 | None | None | 13 | 0.105 (n=233) |
| china-deval-2015 | ok | -0.911 | -2.709 | None | None | 2 | 0.099 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 11.609 | -4.536 | None | None | 2 | 0.344 (n=86) |
| set-2024-25-political | ok | 6.432 | -4.385 | None | None | 14 | 0.443 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-set100_L60

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -1.623 | -8.34 | None | None | 7 | 0.083 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -4.726 | -4.726 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -2.8 | -8.439 | None | None | 5 | 0.273 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-set50_L20

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 5.296 | -3.377 | None | None | 1 | 0.052 (n=59) |
| bear-2022 | ok | -8.135 | -9.365 | None | None | 17 | 0.078 (n=233) |
| china-deval-2015 | ok | -1.074 | -3.011 | None | None | 2 | 0.109 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 10.79 | -4.789 | None | None | 2 | 0.343 (n=86) |
| set-2024-25-political | ok | 3.606 | -6.76 | None | None | 17 | 0.454 (n=283) |

## trendline-phase1/ledger_trend-regression-channel_idx-set50_L60

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 0.464 | -7.325 | None | None | 7 | 0.064 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -4.83 | -4.83 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -6.511 | -12.409 | None | None | 5 | 0.323 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n120-atr-trail-3@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -6.233 | -7.807 | None | None | 8 | 0.088 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 7.271 | -3.417 | None | None | 6 | 0.259 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n120-donchian-low-10@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -9.779 | -11.293 | None | None | 8 | 0.075 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 5.63 | -4.241 | None | None | 6 | 0.275 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n120-donchian-low-20@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -9.255 | -14.125 | None | None | 6 | 0.154 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 7.659 | -4.697 | None | None | 3 | 0.315 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n55-atr-trail-3@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -8.817 | -10.348 | None | None | 10 | 0.151 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.291 | -5.203 | None | None | 2 | 0.119 (n=86) |
| set-2024-25-political | ok | 11.05 | -3.907 | None | None | 6 | 0.294 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n55-donchian-low-10@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -12.265 | -13.738 | None | None | 10 | 0.128 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -3.269 | -8.568 | None | None | 2 | 0.163 (n=86) |
| set-2024-25-political | ok | 9.351 | -4.726 | None | None | 6 | 0.308 (n=283) |

## trendline-phase2/ledger_trend-donchian_basket-ew_n55-donchian-low-20@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -13.517 | -18.158 | None | None | 8 | 0.22 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | -0.303 | -8.432 | None | None | 1 | 0.172 (n=86) |
| set-2024-25-political | ok | 11.451 | -5.18 | None | None | 3 | 0.344 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n120-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.493 | -12.734 | None | None | 3 | 0.014 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 29.276 | -6.563 | None | None | 3 | 0.277 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n120-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 4.303 | -11.192 | None | None | 3 | 0.008 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 23.82 | -6.563 | None | None | 5 | 0.252 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n120-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.245 | -18.47 | None | None | 3 | 0.111 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 35.594 | -6.563 | None | None | 1 | 0.283 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | None | None | 0 | None (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n55-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 2.744 | -13.292 | None | None | 5 | 0.001 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 36.806 | -6.563 | None | None | 3 | 0.303 (n=180) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.769 | -7.766 | None | None | 4 | 0.137 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n55-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 8.491 | -11.761 | None | None | 5 | 0.021 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 33.0 | -6.563 | None | None | 5 | 0.279 (n=180) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.433 | -7.434 | None | None | 6 | 0.08 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-mai_n55-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.01 | -18.992 | None | None | 5 | 0.092 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 36.566 | -6.563 | None | None | 2 | 0.374 (n=180) |
| set-2020-covid | ok | 7.746 | -3.193 | None | None | 1 | 0.198 (n=86) |
| set-2024-25-political | ok | -6.927 | -7.922 | None | None | 4 | 0.135 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n120-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.725 | -5.141 | None | None | 1 | 0.121 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 3.86 | -2.749 | None | None | 1 | 0.305 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 1.375 | -5.528 | None | None | 3 | 0.306 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n120-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.968 | -3.168 | None | None | 3 | 0.017 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 1.452 | -2.895 | None | None | 4 | 0.286 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | -0.048 | -4.51 | None | None | 6 | 0.225 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n120-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.725 | -5.141 | None | None | 1 | 0.121 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 3.86 | -2.749 | None | None | 1 | 0.305 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.032 | -4.916 | None | None | 3 | 0.303 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n55-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.701 | -8.387 | None | None | 4 | 0.144 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 4.553 | -3.747 | None | None | 3 | 0.428 (n=180) |
| set-2020-covid | ok | -1.551 | -7.735 | None | None | 2 | 0.215 (n=86) |
| set-2024-25-political | ok | 12.019 | -4.972 | None | None | 3 | 0.453 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n55-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.02 | -5.577 | None | None | 6 | 0.044 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 1.391 | -2.895 | None | None | 8 | 0.376 (n=180) |
| set-2020-covid | ok | -1.551 | -7.735 | None | None | 2 | 0.215 (n=86) |
| set-2024-25-political | ok | 10.447 | -3.804 | None | None | 6 | 0.403 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set100_n55-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.001 | -7.713 | None | None | 4 | 0.141 (n=233) |
| china-deval-2015 | ok | -1.055 | -1.055 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 4.553 | -3.747 | None | None | 3 | 0.428 (n=180) |
| set-2020-covid | ok | -2.346 | -8.479 | None | None | 2 | 0.245 (n=86) |
| set-2024-25-political | ok | 12.744 | -4.357 | None | None | 3 | 0.451 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n120-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.817 | -5.803 | None | None | 3 | 0.13 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 3.471 | -2.706 | None | None | 1 | 0.303 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 1.835 | -5.364 | None | None | 3 | 0.3 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n120-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.802 | -3.765 | None | None | 5 | 0.035 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 2.311 | -1.898 | None | None | 4 | 0.27 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.614 | -4.51 | None | None | 4 | 0.229 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n120-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -2.817 | -5.803 | None | None | 3 | 0.13 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=138) |
| set-2014-coup | ok | 3.471 | -2.706 | None | None | 1 | 0.303 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | None | None | 0 | None (n=86) |
| set-2024-25-political | ok | 2.365 | -4.871 | None | None | 3 | 0.3 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n55-atr-trail-3@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -5.047 | -8.253 | None | None | 4 | 0.129 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 4.442 | -3.507 | None | None | 3 | 0.426 (n=180) |
| set-2020-covid | ok | -0.971 | -7.948 | None | None | 2 | 0.217 (n=86) |
| set-2024-25-political | ok | 12.523 | -4.801 | None | None | 3 | 0.449 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n55-donchian-low-10@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.181 | -5.428 | None | None | 6 | 0.036 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 5.183 | -2.084 | None | None | 6 | 0.379 (n=180) |
| set-2020-covid | ok | -0.971 | -7.948 | None | None | 2 | 0.217 (n=86) |
| set-2024-25-political | ok | 13.384 | -3.798 | None | None | 4 | 0.406 (n=283) |

## trendline-phase2/ledger_trend-donchian_idx-set50_n55-donchian-low-20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -4.251 | -7.484 | None | None | 4 | 0.127 (n=233) |
| china-deval-2015 | ok | -1.136 | -1.136 | None | None | 1 | 0.052 (n=138) |
| set-2014-coup | ok | 4.442 | -3.507 | None | None | 3 | 0.426 (n=180) |
| set-2020-covid | ok | -2.059 | -8.959 | None | None | 2 | 0.246 (n=86) |
| set-2024-25-political | ok | 13.109 | -4.305 | None | None | 3 | 0.449 (n=283) |

## trendline-phase2/ledger_trend-pivot-trendline_idx-mai_canonical

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 9.136 | -8.104 | None | None | 3 | 0.298 (n=59) |
| bear-2022 | ok | 22.236 | -10.069 | None | None | 12 | 0.048 (n=233) |
| china-deval-2015 | ok | -0.625 | -2.306 | None | None | 2 | 0.268 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 23.281 | -8.104 | None | None | 4 | 0.597 (n=86) |
| set-2024-25-political | ok | 7.88 | -8.633 | None | None | 10 | 0.348 (n=283) |

## trendline-phase2/ledger_trend-pivot-trendline_idx-set100_canonical

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 20.619 | -5.186 | None | None | 1 | 0.087 (n=59) |
| bear-2022 | ok | -9.891 | -11.014 | None | None | 11 | 0.046 (n=233) |
| china-deval-2015 | ok | 8.47 | -2.766 | None | None | 1 | 0.307 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 22.623 | -8.479 | None | None | 2 | 0.523 (n=86) |
| set-2024-25-political | ok | 8.905 | -12.507 | None | None | 14 | 0.641 (n=283) |

## trendline-phase2/ledger_trend-pivot-trendline_idx-set50_canonical

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 19.727 | -5.171 | None | None | 1 | 0.085 (n=59) |
| bear-2022 | ok | -4.204 | -8.383 | None | None | 9 | 0.131 (n=233) |
| china-deval-2015 | ok | 9.568 | -2.885 | None | None | 1 | 0.334 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 20.456 | -8.959 | None | None | 2 | 0.521 (n=86) |
| set-2024-25-political | ok | 1.68 | -17.755 | None | None | 16 | 0.663 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_basket-ew_L20@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | -0.15 | -0.15 | None | None | 1 | 0.023 (n=59) |
| bear-2022 | ok | -15.605 | -17.099 | None | None | 19 | 0.114 (n=233) |
| china-deval-2015 | ok | -3.623 | -4.322 | None | None | 3 | 0.385 (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 12.627 | -8.568 | None | None | 2 | 0.148 (n=86) |
| set-2024-25-political | ok | 9.093 | -11.607 | None | None | 14 | 0.49 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_basket-ew_L60@decile-cohort

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -0.778 | -7.232 | None | None | 6 | 0.171 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | None | None | 0 | None (n=37) |
| set-2014-coup | no-coverage | None | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 2.758 | -4.962 | None | None | 1 | 0.079 (n=86) |
| set-2024-25-political | ok | -5.842 | -9.096 | None | None | 6 | 0.212 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-mai_L20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 3.116 | -4.681 | None | None | 3 | 0.127 (n=59) |
| bear-2022 | ok | -5.15 | -19.308 | None | None | 15 | -0.007 (n=233) |
| china-deval-2015 | ok | -6.291 | -7.198 | None | None | 8 | 0.004 (n=138) |
| set-2014-coup | ok | 26.884 | -6.703 | None | None | 8 | 0.282 (n=180) |
| set-2020-covid | ok | 11.284 | -4.141 | None | None | 5 | 0.263 (n=86) |
| set-2024-25-political | ok | 2.56 | -8.344 | None | None | 8 | 0.289 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-mai_L60@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -6.455 | -20.352 | None | None | 7 | 0.116 (n=233) |
| china-deval-2015 | ok | -3.491 | -6.158 | None | None | 2 | 0.033 (n=138) |
| set-2014-coup | ok | -3.313 | -9.336 | None | None | 7 | 0.358 (n=180) |
| set-2020-covid | ok | -1.613 | -1.75 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -3.908 | -4.149 | None | None | 3 | 0.169 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-set100_L20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 5.25 | -3.42 | None | None | 1 | 0.053 (n=59) |
| bear-2022 | ok | -7.607 | -8.678 | None | None | 13 | 0.105 (n=233) |
| china-deval-2015 | ok | -4.135 | -4.85 | None | None | 6 | 0.045 (n=138) |
| set-2014-coup | ok | 0.24 | -5.632 | None | None | 10 | 0.416 (n=180) |
| set-2020-covid | ok | 11.609 | -4.536 | None | None | 2 | 0.344 (n=86) |
| set-2024-25-political | ok | 6.432 | -4.385 | None | None | 14 | 0.443 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-set100_L60@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | -1.623 | -8.34 | None | None | 7 | 0.083 (n=233) |
| china-deval-2015 | ok | -3.339 | -5.683 | None | None | 2 | 0.054 (n=138) |
| set-2014-coup | ok | -1.461 | -6.611 | None | None | 5 | 0.551 (n=180) |
| set-2020-covid | ok | -4.726 | -4.726 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -2.8 | -8.439 | None | None | 5 | 0.273 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-set50_L20@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 5.296 | -3.377 | None | None | 1 | 0.052 (n=59) |
| bear-2022 | ok | -8.136 | -9.365 | None | None | 17 | 0.078 (n=233) |
| china-deval-2015 | ok | -4.705 | -5.431 | None | None | 6 | 0.053 (n=138) |
| set-2014-coup | ok | 1.548 | -6.358 | None | None | 9 | 0.497 (n=180) |
| set-2020-covid | ok | 10.79 | -4.789 | None | None | 2 | 0.343 (n=86) |
| set-2024-25-political | ok | 3.606 | -6.76 | None | None | 17 | 0.454 (n=283) |

## trendline-phase2/ledger_trend-regression-channel_idx-set50_L60@pre2016-index-window

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | None | None | 0 | None (n=59) |
| bear-2022 | ok | 0.464 | -7.325 | None | None | 7 | 0.064 (n=233) |
| china-deval-2015 | ok | -3.448 | -5.809 | None | None | 2 | 0.063 (n=138) |
| set-2014-coup | ok | -1.268 | -6.359 | None | None | 5 | 0.548 (n=180) |
| set-2020-covid | ok | -4.83 | -4.83 | None | None | 2 | 0.124 (n=86) |
| set-2024-25-political | ok | -6.511 | -12.409 | None | None | 5 | 0.323 (n=283) |

## set-sector-ls-v2/ledger_ls_sector-mom12-ls_mom12_regime6m_lsv2

| episode | status | net% | maxDD% | turnover% | regime flips | exposure flips | bench corr |
|---|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=3) |
| bear-2022 | ok | -5.949 | -8.724 | 1172.04 | 2 | 2 | 0.384 (n=12) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=7) |
| set-2014-coup | ok | 1.656 | -1.708 | 715.34 | 3 | 3 | 0.539 (n=9) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 0 | 0 | None (n=5) |
| set-2024-25-political | ok | 10.846 | -0.25 | 938.15 | 3 | 3 | 0.065 (n=14) |
