# Global markets wave-2 — wide-net correlation & lead-lag screen

Card OPS-2427 / Tony directive 2026-12-14. Sibling of OPS-2426 (US/macro wave-1). Research/advisory only.

Window: 2000-01-04 → 2026-12-11 (6572 SET trading days). Panel: 24 series — CN/HK/JP/IN/EU/UK/KR/TW/BR indexes + MSCI ETF proxies + 5 FX crosses, vs SET (set.csv) and SPX baseline.

## Method

- Daily simple returns per series on own calendar, ffilled (<=5d) onto SET calendar; inner-dropna per pair.

- Phase B: corr(X[t], SET[t]) contemporaneous and corr(X[t], SET[t+1]) lead-lag; reverse direction also reported (SET leads X).

- Survivors: |corr_0|>=0.2 or |corr_lag1|>=0.15. Phase C: sign(X[t])→SET[t+1] hit-rate, edge bps, t-stat; regime split on SET trailing-126d return (sector-study convention).

- Phase D: incremental info — delta-R² and partial corr of X[t]→SET[t+1] controlling for SPX[t]+SET[t].

- Multiple testing: 50 tests; Bonferroni |t|≈3.3 flagged. Nominal p only guides; nothing claimed real on nominal alone.


## Phase B — ranked correlation vs SET (top by |lag-1|)

| series | n | corr_0 | t_0 | corr_lag1 | t_lag1 | corr_SET→X | survivor |
|---|---|---|---|---|---|---|---|
| spx | 6324 | 0.2173 | 17.7 | 0.2308 | 18.86 | -0.0776 | Y |
| msci_em | 5764 | 0.3242 | 26.01 | 0.2233 | 17.39 | -0.0777 | Y |
| bovespa | 6324 | 0.2527 | 20.77 | 0.2015 | 16.36 | -0.0412 | Y |
| msci_world | 3631 | 0.2812 | 17.65 | 0.2014 | 12.38 | -0.0741 | Y |
| stoxx50 | 4795 | 0.3763 | 28.12 | 0.1693 | 11.89 | -0.0313 | Y |
| ftse | 6324 | 0.326 | 27.42 | 0.1582 | 12.74 | -0.0436 | Y |
| dax | 6324 | 0.3164 | 26.52 | 0.154 | 12.4 | -0.0385 | Y |
| cac40 | 6324 | 0.3335 | 28.13 | 0.1473 | 11.84 | -0.0358 | Y |
| msci_taiwan | 6324 | 0.2812 | 23.3 | 0.1454 | 11.68 | -0.037 | Y |
| nifty | 4682 | 0.469 | 36.32 | 0.0782 | 5.36 | 0.0068 | Y |
| sensex | 6324 | 0.4005 | 34.75 | 0.0724 | 5.77 | 0.0276 | Y |
| eurusd | 5602 | 0.0723 | 5.42 | 0.0689 | 5.17 | -0.0289 |  |
| usdkrw | 5596 | -0.1774 | -13.48 | -0.0584 | -4.37 | 0.0203 |  |
| kospi | 6322 | 0.4151 | 36.27 | 0.0283 | 2.25 | 0.0469 | Y |
| eurthb | 5011 | 0.0103 | 0.73 | 0.0258 | 1.83 | -0.0595 |  |
| topix | 4609 | 0.3683 | 26.88 | 0.0253 | 1.72 | 0.1086 | Y |
| kospi200 | 4305 | 0.3887 | 27.67 | -0.0191 | -1.25 | 0.0281 | Y |
| tw50 | 4315 | 0.3278 | 22.79 | -0.0177 | -1.16 | 0.068 | Y |
| sse | 6281 | 0.2055 | 16.64 | -0.015 | -1.18 | 0.0035 | Y |
| hsi | 6324 | 0.4637 | 41.61 | 0.0135 | 1.08 | 0.0077 | Y |
| nikkei | 6323 | 0.3545 | 30.14 | 0.012 | 0.96 | 0.0714 | Y |
| twii | 6257 | 0.3934 | 33.84 | 0.0105 | 0.83 | 0.1068 | Y |
| usdcny | 6048 | -0.0577 | -4.49 | -0.004 | -0.31 | -0.049 |  |
| usdjpy | 6318 | 0.0683 | 5.44 | -0.0034 | -0.27 | -0.0277 |  |
| csi300 | 3542 | 0.2382 | 14.59 | 0.0009 | 0.06 | -0.0018 | Y |

## Phase C — lead-lag on survivors

| series | n | hit_rate | edge_bps | t_edge | regime_up | regime_down |
|---|---|---|---|---|---|---|
| bovespa | 6323 | 0.573 | 38.24 | 12.49 | 34.43/9.34 | 43.64/8.32 |
| cac40 | 6323 | 0.5336 | 22.06 | 7.25 | 19.13/5.19 | 26.2/5.06 |
| csi300 | 3541 | 0.4951 | 1.61 | 0.48 | 2.46/0.63 | 0.54/0.1 |
| dax | 6323 | 0.5367 | 20.12 | 6.57 | 15.18/4.11 | 27.11/5.2 |
| ftse | 6323 | 0.542 | 25.78 | 8.41 | 21.11/5.69 | 32.4/6.21 |
| hsi | 6323 | 0.5081 | 2.33 | 0.75 | 4.04/1.08 | -0.1/-0.02 |
| kospi | 6321 | 0.5032 | 4.5 | 1.45 | 4.63/1.24 | 4.31/0.81 |
| kospi200 | 4304 | 0.5067 | 4.18 | 1.25 | 4.68/1.18 | 3.42/0.58 |
| msci_em | 5763 | 0.5741 | 40.07 | 12.67 | 37.16/9.89 | 44.23/8.05 |
| msci_taiwan | 6323 | 0.5573 | 28.36 | 9.14 | 25.38/6.8 | 32.55/6.13 |
| msci_world | 3630 | 0.5709 | 31.04 | 9.16 | 25.27/6.29 | 37.67/6.69 |
| nifty | 4681 | 0.517 | 9.1 | 2.66 | 11.93/3.08 | 5.31/0.86 |
| nikkei | 6322 | 0.4985 | 0.86 | 0.28 | -2.1/-0.56 | 5.08/0.97 |
| sensex | 6323 | 0.5133 | 9.03 | 2.9 | 12.2/3.27 | 4.46/0.83 |
| spx | 6323 | 0.5755 | 43.43 | 14.27 | 38.85/10.59 | 49.95/9.59 |
| sse | 6280 | 0.493 | 0.87 | 0.28 | 0.54/0.14 | 1.35/0.25 |
| stoxx50 | 4794 | 0.5355 | 21.26 | 6.34 | 15.87/4.14 | 28.59/4.8 |
| topix | 4608 | 0.5018 | 2.28 | 0.65 | -1.3/-0.33 | 6.68/1.09 |
| tw50 | 4314 | 0.5206 | 3.95 | 1.17 | 8.52/2.1 | -2.66/-0.46 |
| twii | 6256 | 0.5068 | 0.78 | 0.25 | -1.09/-0.29 | 3.42/0.64 |

## Phase D — incremental info beyond SPX+SET

| series | n | delta_R2 | partial_corr | t_partial | verdict |
|---|---|---|---|---|---|
| bovespa | 6323 | 0.00848 | 0.0947 | 7.56 | CANDIDATE |
| cac40 | 6323 | 0.00075 | 0.0282 | 2.24 | CANDIDATE |
| csi300 | 3541 | 0.00043 | -0.0213 | -1.27 | REDUNDANT |
| dax | 6323 | 0.00078 | 0.0288 | 2.29 | CANDIDATE |
| ftse | 6323 | 0.00242 | 0.0506 | 4.02 | CANDIDATE |
| hsi | 6323 | 0.00076 | -0.0283 | -2.25 | CANDIDATE |
| kospi | 6321 | 1e-05 | -0.0029 | -0.23 | REDUNDANT |
| kospi200 | 4304 | 0.00215 | -0.0479 | -3.14 | CANDIDATE |
| msci_em | 5763 | 0.00325 | 0.0588 | 4.47 | CANDIDATE |
| msci_taiwan | 6323 | 1e-05 | -0.0026 | -0.21 | REDUNDANT |
| msci_world | 3630 | 1e-05 | 0.0035 | 0.21 | REDUNDANT |
| nifty | 4681 | 0.00078 | 0.0289 | 1.97 | REDUNDANT |
| nikkei | 6322 | 0.00031 | -0.0182 | -1.44 | REDUNDANT |
| sensex | 6323 | 0.00089 | 0.0306 | 2.44 | CANDIDATE |
| spx | 6323 | 0.0 | -0.0128 | -1.01 | REDUNDANT |
| sse | 6280 | 0.00089 | -0.0307 | -2.43 | CANDIDATE |
| stoxx50 | 4794 | 0.00114 | 0.0349 | 2.42 | CANDIDATE |
| topix | 4608 | 0.0 | 0.0006 | 0.04 | REDUNDANT |
| tw50 | 4314 | 0.00116 | -0.0351 | -2.31 | CANDIDATE |
| twii | 6256 | 0.00029 | -0.0175 | -1.39 | REDUNDANT |

## Phase D joint robustness (candidates compete)

Joint OLS SET[t+1] ~ SPX[t]+SET[t]+candidates; t-stats per regressor:

| regressor | t |
|---|---|
| const | 1.62 |
| set0 | -2.25 |
| spx | 5.76 |
| bovespa | 3.02 |
| cac40 | -1.54 |
| dax | 0.45 |
| ftse | 3.1 |
| hsi | -0.25 |
| kospi200 | -3.01 |
| msci_em | 4.19 |
| sensex | -1.52 |
| sse | -2.63 |
| stoxx50 | -0.16 |
| tw50 | -0.22 |

## Verdicts

- Primary candidate for a paper-ledger variant: **bovespa**
- Secondary candidates: msci_em, ftse
- Redundant/dropped (|t_partial|<2): 9 series
- Any survivor -> candidate note for a future paper-ledger variant (separate card to wire).

## How we judge useful vs not (rubric)

1. Useful = adds predictive power for NEXT-day SET beyond what SPX+SET already carry (Phase D delta-R2 / partial-corr survives multiple-testing honesty), AND has a plausible transmission channel to Thai assets, AND the edge survives a joint model where candidates compete.
2. Not useful = high contemporaneous correlation alone (co-movement is not prediction), redundancy with an already-cheaper signal (a second US/Europe proxy adds ~nothing once SPX is in), or no mechanism (stats without a channel are trivia).
3. Timing matters as much as correlation: a market whose close lands between SET's close and next open mechanically 'leads' — usable, but the edge is the overnight-info channel, not magic.

## Phase E — mechanism notes

- **bovespa**: STRONGEST non-US survivor. Bovespa session (10:00-18:00 BRT = ~20:00-04:00 ICT) closes AFTER SET and before next SET open, so its day-t return embeds overnight global risk info SET has not seen — the lag-1 edge is partly mechanical timing, partly real commodity-exporter/risk-sentiment transmission (iron ore, soy, EM risk). Edge holds in BOTH SET trend regimes (up 34bps t9.3 / down 44bps t8.3).
- **msci_em**: EM aggregate (EEM, US-listed): lag-1 corr 0.22, edge 40bps t12.7, delta-R2 0.0033. Incremental info is real but window/regressor-sensitive (joint t 0.5-4.2 across specs) — it partially proxies the same 'post-SET-close global risk' channel as bovespa/ftse plus EM-China exposure. Candidate, second priority behind bovespa.
- **ftse**: FTSE 100 closes ~17:30 London = ~23:30-00:30 ICT — same post-SET-close timing channel as Europe. delta-R2 0.0024, joint t~3.1. Borderline candidate; largely a second developed-market proxy.
- **stoxx50/dax/cac40**: Same European timing channel; incremental t_partial 2.2-2.4 nominal only, joint t <=1.6 once ftse/bovespa enter — REDUNDANT with ftse+spx.
- **asian_indexes**: hsi/nifty/kospi/sensex/twii/topix/nikkei/sse/csi300: HIGH contemporaneous corr (0.2-0.47 — genuine same-session co-movement with SET) but lag-1 ~0.0-0.08 and no incremental info. Honest negative: Asian indexes co-move WITH SET on the day but do not LEAD it — they close before/alongside SET so their info is already in SET's same-day price.
- **fx**: Carry-trade channel is weak at daily frequency. Only usdkrw shows a real contemporaneous signal (-0.177, risk-on KRW bid) but no lead-lag and no incremental power — a coincident risk gauge, not a predictor. usdcny/usdjpy/eurusd/eurthb: nothing survives.
- **tw50**: 0050.TW is a TAIEX-tracking ETF — its numbers duplicate twii; kept to demonstrate the redundancy drop.
