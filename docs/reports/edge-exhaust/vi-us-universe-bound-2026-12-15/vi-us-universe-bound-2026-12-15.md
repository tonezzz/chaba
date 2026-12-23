# VI-US universe-bound analysis — 2026-12-15

Card `edge-exhaust-vi-us-universe-bound` (OPS-2544). Machine-
readable artifact: `vi-us-universe-bound-report.json` (same dir). Inputs: tiered Wikipedia universes (`vi-us-universe-tiers.py`), per-tier PIT backtests (`vi-backtest.py --us-file`), rule-faithful replays (`vi-paper-replay.py --cost-rt`), current EDGAR scores (`vi-us-score.py --symbols-file`).

## Tiers

| tier | names | added |
|---|---|---|
| t1 | 89 | 89 |
| t2 | 521 | 432 |
| t3 | 920 | 399 |
| t4 | 1276 | 356 |

t1 = incumbent 89-name US_TICKERS (verbatim); t2 = +S&P500/NDX100 remainder; t3 = +S&P400; t4 = +S&P600. Added names liquidity-screened at >=$25M median daily dollar volume; t1 unscreened for comparability with vi-backtest-2026-12-13.

## Rank-score edge per tier (vi-backtest obs, publication-lag PIT, survivorship-biased current members)

| tier | n_obs | dates | ρ/date 12m | Q5-Q1 12m | hit% 12m |
|---|---|---|---|---|---|
| t1 | 1574 | 14 | 0.041 | +5.0% | +47.4% |
| t2 | 9089 | 14 | -0.055 | -39.8% | +33.8% |
| t3 | 16108 | 14 | -0.042 | -28.5% | +38.4% |
| t4 | 22353 | 14 | -0.035 | -26.0% | +38.7% |

## Book-rule replay per tier (absolute gate score>=60 & px<=0.77*IV, top-quintile fallback, quarterly, EW)

| tier | cost RT | total ret | bench | excess | CAGR | rule mix |
|---|---|---|---|---|---|---|
| t1 | 10.00% | +136.8% | +109.1% | +27.7% | +22.5% | gate:10, top-quintile:8 |
| t1 | 15.00% | +136.1% | +109.1% | +27.0% | +22.4% | gate:10, top-quintile:8 |
| t2 | 10.00% | +140.3% | +134.9% | +5.4% | +22.9% | gate:18 |
| t2 | 15.00% | +139.6% | +134.9% | +4.7% | +22.9% | gate:18 |
| t3 | 10.00% | +160.8% | +120.5% | +40.3% | +25.3% | gate:18 |
| t3 | 15.00% | +160.1% | +120.5% | +39.6% | +25.3% | gate:18 |
| t4 | 10.00% | +150.1% | +122.2% | +28.0% | +24.1% | gate:18 |
| t4 | 15.00% | +149.4% | +122.2% | +27.2% | +24.0% | gate:18 |

## Bias bound

- Book excess (cost 0.15% RT): t1 +27.0% vs t4 +27.2% -> delta -0.2%
- Rank Q5-Q1 12m: t1 +5.0% vs t4 -26.0% -> delta +31.0%

## Score-degradation audit — absolute gate vs rank-top-quintile

- **t1**: 0/18 dates identical books; mean Jaccard 0.23 (min 0.00); mean |abs\rank| 5.6, |rank\abs| 12.3; fwd3 abs−rank +0.33%, abs−bench +1.44%, rank−bench +1.11%
- **t2**: 0/18 dates identical books; mean Jaccard 0.13 (min 0.08); mean |abs\rank| 8.8, |rank\abs| 87.2; fwd3 abs−rank +1.08%, abs−bench +0.26%, rank−bench -0.83%
- **t3**: 0/18 dates identical books; mean Jaccard 0.15 (min 0.10); mean |abs\rank| 18.7, |rank\abs| 150.1; fwd3 abs−rank +1.60%, abs−bench +1.11%, rank−bench -0.49%
- **t4**: 0/18 dates identical books; mean Jaccard 0.17 (min 0.12); mean |abs\rank| 31.2, |rank\abs| 201.3; fwd3 abs−rank +1.50%, abs−bench +0.78%, rank−bench -0.72%

## Current-snapshot vi-us-score (EDGAR, 2026-12-15)

| tier | scored | gate-eligible | gate rate | degenerate | excluded | mean score |
|---|---|---|---|---|---|---|
| t1 | 81 | 1 | +1.2% | 11 | 8 | 60.3 |
| t2 | 491 | 14 | +2.9% | 70 | 30 | 58.8 |
| t3 | 857 | 34 | +4.0% | 113 | 62 | 58.7 |
| t4 | 1189 | 50 | +4.2% | 158 | 85 | 57.5 |
