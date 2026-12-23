# Capacity analysis — Wave-1 basket strategies

Card `trading-execution-realism-capacity` · generated `2026-12-18T18:34:46+00:00`
Machine-readable: `capacity-analysis.json`; per-event detail:
`capacity-pick-events.csv`.

ADV = trailing 252d median close×volume (THB/day) — the same panel `score_wave1.py` uses for scores. Participation = traded (or position) notional ÷ ADV. Cost sensitivity uses the opt-in `--adv-cost-model`: per-name per-side cost = 0.15% + 0.5×σ₆₀d×√participation, capped at 0.05 — strategy rules and committed flat-cost scorecards unchanged.

## neglect-liquidity — set100_stocks

- window ['2016-01-04', '2026-12-17']; flat-cost return 579.3% vs bench 18.39% (Sharpe 1.06)
- pick ADV (M THB/day): p10 2.5, median 19.3, p90 35.7 (n=870); binding (min-ADV pick) median 2.3

| book (M THB) | total_ret % | Sharpe | MaxDD % | mean rebal cost bps | max rebal cost bps |
|---|---|---|---|---|---|
| flat (unit book) | 579.3 | 1.06 | -63.8 | — | — |
| 1 | 573.05 | 1.05 | -63.84 | 3.2 | 35.8 |
| 5 | 565.4 | 1.05 | -63.88 | 4.5 | 61.5 |
| 10 | 559.72 | 1.04 | -63.91 | 5.5 | 80.8 |
| 25 | 549.12 | 1.03 | -63.97 | 7.4 | 110.8 |
| 50 | 538.29 | 1.02 | -64.04 | 9.3 | 130.4 |
| 100 | 523.27 | 1.01 | -64.13 | 12.0 | 158.1 |

Book-cap grid (entry notional = book/n_picks vs min-pick ADV; M THB, percentiles across rebalances):

| participation | horizon | p10 | median | p90 |
|---|---|---|---|---|
| 10% | 1d | 0.1 | 2.3 | 14.7 |
| 10% | 5d | 0.4 | 11.3 | 73.5 |
| 20% | 1d | 0.1 | 4.5 | 29.4 |
| 20% | 5d | 0.7 | 22.7 | 146.9 |
| 30% | 1d | 0.2 | 6.8 | 44.1 |
| 30% | 5d | 1.1 | 34.0 | 220.4 |

- book 1M THB — trade participation %: p50 0.31, p90 0.69, p99 3.5, max 7.65; position (hold) %: p50 0.52, p90 3.96, p99 141.4, max 359.56; trades over 20% ADV: 0, over 30%: 0
- book 5M THB — trade participation %: p50 1.55, p90 3.45, p99 17.52, max 38.27; position (hold) %: p50 2.59, p90 19.79, p99 707.02, max 1797.79; trades over 20% ADV: 1, over 30%: 1
- book 10M THB — trade participation %: p50 3.09, p90 6.9, p99 35.04, max 76.54; position (hold) %: p50 5.19, p90 39.58, p99 1414.05, max 3595.57; trades over 20% ADV: 3, over 30%: 2
- book 25M THB — trade participation %: p50 7.73, p90 17.25, p99 87.58, max 191.34; position (hold) %: p50 12.97, p90 98.97, p99 3535.12, max 8988.93; trades over 20% ADV: 9, over 30%: 6
- book 50M THB — trade participation %: p50 15.46, p90 34.5, p99 175.16, max 382.68; position (hold) %: p50 25.93, p90 197.92, p99 7070.23, max 17977.85; trades over 20% ADV: 28, over 30%: 14
- book 100M THB — trade participation %: p50 30.91, p90 69.01, p99 350.32, max 765.35; position (hold) %: p50 51.87, p90 395.85, p99 14140.47, max 35955.7; trades over 20% ADV: 111, over 30%: 66

## neglect-liquidity — set50_stocks

- window ['2016-01-04', '2026-12-17']; flat-cost return 452.37% vs bench 23.15% (Sharpe 0.89)
- pick ADV (M THB/day): p10 0.7, median 29.3, p90 140.6 (n=870); binding (min-ADV pick) median 0.3

| book (M THB) | total_ret % | Sharpe | MaxDD % | mean rebal cost bps | max rebal cost bps |
|---|---|---|---|---|---|
| flat (unit book) | 452.37 | 0.89 | -49.21 | — | — |
| 1 | 444.01 | 0.89 | -49.22 | 4.0 | 47.3 |
| 5 | 433.84 | 0.88 | -49.22 | 6.2 | 79.9 |
| 10 | 426.33 | 0.87 | -49.23 | 7.8 | 104.3 |
| 25 | 411.71 | 0.86 | -49.23 | 11.0 | 152.7 |
| 50 | 396.69 | 0.84 | -49.24 | 14.4 | 207.2 |
| 100 | 380.54 | 0.83 | -49.25 | 18.1 | 284.3 |

Book-cap grid (entry notional = book/n_picks vs min-pick ADV; M THB, percentiles across rebalances):

| participation | horizon | p10 | median | p90 |
|---|---|---|---|---|
| 10% | 1d | 0.0 | 0.3 | 3.5 |
| 10% | 5d | 0.2 | 1.3 | 17.6 |
| 20% | 1d | 0.1 | 0.5 | 7.1 |
| 20% | 5d | 0.4 | 2.6 | 35.3 |
| 30% | 1d | 0.1 | 0.8 | 10.6 |
| 30% | 5d | 0.5 | 3.9 | 52.9 |

- book 1M THB — trade participation %: p50 0.14, p90 5.76, p99 19.16, max 105.53; position (hold) %: p50 0.34, p90 13.83, p99 281.99, max 563.38; trades over 20% ADV: 1, over 30%: 1
- book 5M THB — trade participation %: p50 0.7, p90 28.81, p99 95.8, max 527.66; position (hold) %: p50 1.71, p90 69.14, p99 1409.92, max 2816.9; trades over 20% ADV: 19, over 30%: 13
- book 10M THB — trade participation %: p50 1.39, p90 57.63, p99 191.6, max 1055.32; position (hold) %: p50 3.42, p90 138.27, p99 2819.84, max 5633.8; trades over 20% ADV: 30, over 30%: 24
- book 25M THB — trade participation %: p50 3.47, p90 144.07, p99 479.01, max 2638.29; position (hold) %: p50 8.55, p90 345.67, p99 7049.61, max 14084.51; trades over 20% ADV: 41, over 30%: 37
- book 50M THB — trade participation %: p50 6.94, p90 288.14, p99 958.02, max 5276.58; position (hold) %: p50 17.09, p90 691.34, p99 14099.2, max 28169.01; trades over 20% ADV: 45, over 30%: 43
- book 100M THB — trade participation %: p50 13.88, p90 576.29, p99 1916.04, max 10553.17; position (hold) %: p50 34.16, p90 1382.69, p99 28198.41, max 56338.03; trades over 20% ADV: 54, over 30%: 50

## liquidity-gated-momentum — set100_stocks

- window ['2016-01-04', '2026-12-17']; flat-cost return 16.2% vs bench 18.39% (Sharpe 0.18)
- pick ADV (M THB/day): p10 73.4, median 224.9, p90 928.9 (n=870); binding (min-ADV pick) median 66.2

| book (M THB) | total_ret % | Sharpe | MaxDD % | mean rebal cost bps | max rebal cost bps |
|---|---|---|---|---|---|
| flat (unit book) | 16.2 | 0.18 | -50.14 | — | — |
| 1 | 13.96 | 0.17 | -50.28 | 14.9 | 29.3 |
| 5 | 11.24 | 0.16 | -50.45 | 17.7 | 35.8 |
| 10 | 9.25 | 0.15 | -50.58 | 19.7 | 40.7 |
| 25 | 5.41 | 0.14 | -50.83 | 23.8 | 50.4 |
| 50 | 1.23 | 0.12 | -51.11 | 28.5 | 61.3 |
| 100 | -4.4 | 0.1 | -51.51 | 35.0 | 77.2 |

Book-cap grid (entry notional = book/n_picks vs min-pick ADV; M THB, percentiles across rebalances):

| participation | horizon | p10 | median | p90 |
|---|---|---|---|---|
| 10% | 1d | 52.1 | 66.2 | 99.0 |
| 10% | 5d | 260.7 | 330.9 | 494.8 |
| 20% | 1d | 104.3 | 132.3 | 197.9 |
| 20% | 5d | 521.3 | 661.7 | 989.7 |
| 30% | 1d | 156.4 | 198.5 | 296.9 |
| 30% | 5d | 782.0 | 992.6 | 1484.5 |

- book 1M THB — trade participation %: p50 0.04, p90 0.14, p99 0.2, max 0.22; position (hold) %: p50 0.04, p90 0.14, p99 0.19, max 0.2; trades over 20% ADV: 0, over 30%: 0
- book 5M THB — trade participation %: p50 0.21, p90 0.72, p99 0.98, max 1.08; position (hold) %: p50 0.22, p90 0.68, p99 0.96, max 1.0; trades over 20% ADV: 0, over 30%: 0
- book 10M THB — trade participation %: p50 0.42, p90 1.44, p99 1.96, max 2.16; position (hold) %: p50 0.44, p90 1.36, p99 1.92, max 1.99; trades over 20% ADV: 0, over 30%: 0
- book 25M THB — trade participation %: p50 1.06, p90 3.6, p99 4.9, max 5.39; position (hold) %: p50 1.11, p90 3.41, p99 4.79, max 4.98; trades over 20% ADV: 0, over 30%: 0
- book 50M THB — trade participation %: p50 2.12, p90 7.19, p99 9.79, max 10.79; position (hold) %: p50 2.23, p90 6.81, p99 9.59, max 9.97; trades over 20% ADV: 0, over 30%: 0
- book 100M THB — trade participation %: p50 4.23, p90 14.37, p99 19.6, max 21.58; position (hold) %: p50 4.45, p90 13.63, p99 19.18, max 19.93; trades over 20% ADV: 3, over 30%: 0

## liquidity-gated-momentum — set50_stocks

- window ['2016-01-04', '2026-12-17']; flat-cost return 98.96% vs bench 23.15% (Sharpe 0.42)
- pick ADV (M THB/day): p10 104.6, median 357.9, p90 1130.8 (n=870); binding (min-ADV pick) median 94.0

| book (M THB) | total_ret % | Sharpe | MaxDD % | mean rebal cost bps | max rebal cost bps |
|---|---|---|---|---|---|
| flat (unit book) | 98.96 | 0.42 | -40.46 | — | — |
| 1 | 96.61 | 0.41 | -40.56 | 12.2 | 27.0 |
| 5 | 93.75 | 0.4 | -40.69 | 13.9 | 30.7 |
| 10 | 91.63 | 0.4 | -40.79 | 15.2 | 33.5 |
| 25 | 87.5 | 0.39 | -40.98 | 17.7 | 39.0 |
| 50 | 82.95 | 0.38 | -41.19 | 20.5 | 45.3 |
| 100 | 76.7 | 0.36 | -41.49 | 24.5 | 54.1 |

Book-cap grid (entry notional = book/n_picks vs min-pick ADV; M THB, percentiles across rebalances):

| participation | horizon | p10 | median | p90 |
|---|---|---|---|---|
| 10% | 1d | 55.8 | 94.0 | 186.6 |
| 10% | 5d | 279.1 | 469.8 | 933.1 |
| 20% | 1d | 111.6 | 187.9 | 373.2 |
| 20% | 5d | 558.2 | 939.7 | 1866.1 |
| 30% | 1d | 167.5 | 281.9 | 559.8 |
| 30% | 5d | 837.3 | 1409.5 | 2799.2 |

- book 1M THB — trade participation %: p50 0.03, p90 0.1, p99 0.19, max 0.2; position (hold) %: p50 0.03, p90 0.1, p99 0.18, max 0.2; trades over 20% ADV: 0, over 30%: 0
- book 5M THB — trade participation %: p50 0.13, p90 0.51, p99 0.95, max 1.0; position (hold) %: p50 0.14, p90 0.48, p99 0.9, max 1.0; trades over 20% ADV: 0, over 30%: 0
- book 10M THB — trade participation %: p50 0.27, p90 1.03, p99 1.9, max 1.99; position (hold) %: p50 0.28, p90 0.96, p99 1.79, max 1.99; trades over 20% ADV: 0, over 30%: 0
- book 25M THB — trade participation %: p50 0.66, p90 2.57, p99 4.74, max 4.98; position (hold) %: p50 0.7, p90 2.39, p99 4.47, max 4.98; trades over 20% ADV: 0, over 30%: 0
- book 50M THB — trade participation %: p50 1.33, p90 5.15, p99 9.48, max 9.97; position (hold) %: p50 1.4, p90 4.78, p99 8.94, max 9.97; trades over 20% ADV: 0, over 30%: 0
- book 100M THB — trade participation %: p50 2.66, p90 10.29, p99 18.95, max 19.93; position (hold) %: p50 2.79, p90 9.57, p99 17.88, max 19.93; trades over 20% ADV: 0, over 30%: 0

## sector-mom12 — pit_sector_basket

- basis: committed basket-position-lots.csv entry_weight x book vs set_pit_stocks ADV at entry_date; group-balanced weights (~2-4%/name), regime6m gated
- 3674 lots / 190 tickers; ADV at entry (M THB/day): p10 22.6, p50 121.53, p90 824.98

| book (M THB) | entry participation % p50/p90/p99/max | >20% ADV | >30% ADV |
|---|---|---|---|
| 1 | 0.03 / 0.17 / 0.84 / 3.38 | 0 | 0 |
| 5 | 0.15 / 0.85 / 4.18 / 16.9 | 0 | 0 |
| 10 | 0.29 / 1.7 / 8.35 / 33.79 | 7 | 3 |
| 25 | 0.73 / 4.24 / 20.88 / 84.49 | 39 | 21 |
| 50 | 1.46 / 8.49 / 41.76 / 168.97 | 138 | 73 |
| 100 | 2.92 / 16.98 / 83.51 / 337.95 | 315 | 203 |

## mai-dual-momentum

- single index instrument (MAI); not directly tradable — execution caveat already declared in strategy-registry.json; per-name ADV capacity does not apply

## Reading notes

- The flat-cost scorecards are signal-quality measures; the book-size columns show where the ADV-participation cost model starts to dominate returns.
- Book caps bind on the WORST pick each month (min pick ADV), not the median — neglect-liquidity's tail picks are near-zero-ADV names, so the p10-month cap is far below the median-month cap. Max participation figures are likewise driven by those tail names; p90 is the robust read.
- Book caps assume you must establish the full position inside the horizon at a constant participation rate; real execution can slice across days and names unevenly.
- ADV is a trailing median — it lags regime changes and halts; participation on halt-resumption days is understated.
- Headline numbers are same-data comparisons (stock panels refresh daily); they differ slightly from the committed 2026-12-15 scorecards, which is source drift, not a scoring change — verified: pre-change and post-change engines produce identical output on identical data.
