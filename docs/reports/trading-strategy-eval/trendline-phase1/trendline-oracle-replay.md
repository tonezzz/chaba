# Trendline family Oracle replay — basket cells (phase 1)

Generated: `2026-12-19T09:26:15+00:00`

Canonical BUY→SELL round-trips on the funnel basket TR index B per basket-ew cell; actual returns net of all ledger costs (signal flips + monthly cohort turnover); oracle charged flat 0.15%/side only. Index legs N/A per freeze.

| cell | episodes | actual_med_% | oracle_med_% | capture_med_% | regret_med_pp | constr_capture_med_% |
|---|---|---|---|---|---|---|
| trend-donchian_basket-ew_n120-atr-trail-3 | 30 | -0.52 | 2.8 | 5.7 | 2.71 | 33.88 |
| trend-donchian_basket-ew_n120-donchian-low-10 | 24 | -0.35 | 4.43 | 17.33 | 3.17 | 41.03 |
| trend-donchian_basket-ew_n120-donchian-low-20 | 18 | -1.31 | 1.94 | -76.41 | 4.49 | 36.56 |
| trend-donchian_basket-ew_n55-atr-trail-3 | 43 | -0.91 | 2.24 | -7.28 | 2.63 | 32.87 |
| trend-donchian_basket-ew_n55-donchian-low-10 | 36 | -0.9 | 2.64 | -1.1 | 2.8 | 38.08 |
| trend-donchian_basket-ew_n55-donchian-low-20 | 27 | -1.53 | 2.2 | -62.87 | 4.86 | 16.79 |
| trend-regression-channel_basket-ew_L20 | 82 | -1.25 | 1.73 | -77.78 | 2.73 | 6.59 |
| trend-regression-channel_basket-ew_L60 | 29 | -1.07 | 2.3 | -23.09 | 3.88 | 7.4 |

Full detail: `trendline-oracle-replay.json` + `trendline-oracle-episodes.csv`.
