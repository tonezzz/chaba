# SET anomaly scan — 2026-12-30

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-30.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -3.9%, mom12 18.6%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -6.59%, USDTHB mom6m 0.65%)
- day stats: 98 up / 121 down / 10 flat, median -0.00%, mean -0.13% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +25.7 | INSUR (14/17,-) | 15.8 | 18.9 | sector_laggard |
| 2 | BWG | +6.7 | PROF (None/17,-) | -42.9 | -33.3 | dead_cat |
| 3 | PSL | +6.3 | TRANS (16/17,-) | 35.1 | 57.7 | sector_laggard |
| 4 | BYD | +5.1 | FIN (17/17,-) | -18.0 | -30.5 | dead_cat |
| 5 | SPRC | +4.2 | ENERG (4/17,T) | 91.5 | 138.6 | continuation |
| 6 | IRPC | +3.6 | ENERG (4/17,T) | 38.2 | 128.0 | continuation |
| 7 | GBX | +3.6 | FIN (17/17,-) | 3.6 | 16.0 | sector_laggard |
| 8 | GST | +3.5 | ICT (8/17,-) | None | None | unknown |
| 9 | ITD | +3.3 | CONS (1/17,T) | -13.9 | 14.8 | dead_cat |
| 10 | SAMART | +2.6 | ICT (8/17,-) | -0.6 | -0.6 | dead_cat |
| 11 | MIDA | +2.5 | COMM (12/17,-) | -18.0 | 105.0 | dead_cat |
| 12 | RCL | +2.4 | TRANS (16/17,-) | 33.4 | 59.6 | sector_laggard |
| 13 | BTS | +2.3 | TRANS (16/17,-) | -14.1 | -29.8 | dead_cat |
| 14 | CBG | +2.3 | FOOD (6/17,T) | 54.9 | 60.4 | continuation |
| 15 | BLAND | +2.2 | PROP (11/17,-) | 6.8 | 6.8 | sector_laggard |
| 16 | MBK | +2.1 | PROP (11/17,-) | 12.4 | 22.0 | sector_laggard |
| 17 | ONEE | +2.1 | MEDIA (10/17,-) | 1.4 | 32.4 | sector_laggard |
| 18 | AURA | +2.0 | FASHION (None/17,-) | -9.8 | -12.3 | dead_cat |
| 19 | CHG | +1.8 | HELTH (15/17,-) | 7.8 | 5.1 | sector_laggard |
| 20 | DELTA | +1.8 | ETRON (2/17,T) | -37.7 | 7.4 | dead_cat |
| 21 | CKP | +1.8 | ENERG (4/17,T) | -7.4 | -8.2 | dead_cat |
| 22 | TTA | +1.8 | TRANS (16/17,-) | -3.4 | 7.0 | dead_cat |
| 23 | AAV | +1.8 | TRANS (16/17,-) | -46.8 | -50.0 | dead_cat |
| 24 | UVAN | +1.6 | AGRI (9/17,-) | -13.3 | 1.2 | dead_cat |
| 25 | NOBLE | +1.6 | PROP (11/17,-) | -27.5 | -40.8 | dead_cat |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | EMC | -50.0 | CONS (1/17,T) | -50.0 | -66.7 | breakdown |
| 2 | GJS | -11.1 | STEEL (None/17,-) | -38.5 | -33.3 | breakdown |
| 3 | RS | -8.3 | COMM (12/17,-) | -15.4 | -45.0 | breakdown |
| 4 | TRU | -5.2 | AUTO (None/17,-) | -4.2 | -3.7 | breakdown |
| 5 | SOLAR | -5.1 | CONS (1/17,T) | 60.9 | 76.2 | pullback |
| 6 | MRDIYT | -4.9 | COMM (12/17,-) | -6.2 | -3.0 | breakdown |
| 7 | BEAUTY | -3.6 | COMM (12/17,-) | -25.0 | -44.9 | breakdown |
| 8 | JTS | -3.5 | ICT (8/17,-) | -74.5 | -80.7 | breakdown |
| 9 | MJD | -3.2 | PROP (11/17,-) | -6.2 | -16.7 | breakdown |
| 10 | PLANB | -2.7 | MEDIA (10/17,-) | 70.8 | 75.7 | pullback |
| 11 | SJWD | -2.6 | TRANS (16/17,-) | 40.0 | 60.0 | pullback |
| 12 | SCN | -2.5 | ENERG (4/17,T) | -7.1 | -4.9 | breakdown |
| 13 | NEX | -2.4 | AUTO (None/17,-) | -19.0 | -26.4 | breakdown |
| 14 | BJC | -2.3 | COMM (12/17,-) | 53.5 | 40.6 | pullback |
| 15 | AOT | -1.9 | TRANS (16/17,-) | -12.8 | 6.0 | breakdown |
| 16 | SKY | -1.8 | ICT (8/17,-) | -4.5 | 11.8 | breakdown |
| 17 | BEM | -1.7 | TRANS (16/17,-) | 13.9 | 27.9 | pullback |
| 18 | CK | -1.7 | CONS (1/17,T) | -13.2 | 44.9 | breakdown |
| 19 | STECON | -1.7 | CONS (1/17,T) | -16.6 | 167.6 | breakdown |
| 20 | UNIQ | -1.6 | CONS (1/17,T) | -12.4 | -11.1 | breakdown |
| 21 | CCET | -1.6 | ETRON (2/17,T) | -32.6 | 34.2 | breakdown |
| 22 | PR9 | -1.6 | HELTH (15/17,-) | 13.0 | -0.5 | pullback |
| 23 | CPALL | -1.4 | COMM (12/17,-) | 11.5 | 15.9 | pullback |
| 24 | MEGA | -1.4 | COMM (12/17,-) | 0.6 | 2.8 | pullback |
| 25 | SCC | -1.3 | CONMAT (13/17,-) | -2.1 | 27.6 | breakdown |

## Phenotype mix (top gainers)

continuation=3 dead_cat=13 sector_laggard=8 unknown=1 (classified=24)

## Anomaly evaluation

**TRIGGERED:**
- `sector-energ` (sector-momfit-cluster): 14 momentum-fit (mom6>0) gainer-entries (7 distinct symbols) in sector ENERG across 6 runs since 2026-12-23
- `sector-prop` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainer-entries (7 distinct symbols) in sector PROP across 6 runs since 2026-12-23
- `sector-food` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainer-entries (7 distinct symbols) in sector FOOD across 5 runs since 2026-12-23
- `sector-trans` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector TRANS across 4 runs since 2026-12-23
- `sector-bank` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainer-entries (5 distinct symbols) in sector BANK across 2 runs since 2026-12-23
- `sector-cons` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector CONS across 4 runs since 2026-12-23
- `sector-comm` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector COMM across 4 runs since 2026-12-23
- `sector-media` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector MEDIA across 3 runs since 2026-12-23
- `sector-etron` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector ETRON across 2 runs since 2026-12-23
- `sector-petro` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector PETRO across 3 runs since 2026-12-23

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 100.9 | top |
| 2 | ETRON | 98.7 | top |
| 3 | PETRO | 71.2 | top |
| 4 | ENERG | 53.6 | top |
| 5 | BANK | 36.9 | top |
| 6 | FOOD | 35.5 | top |
| 7 | TOURISM | 28.1 | - |
| 8 | ICT | 24.3 | - |
| 9 | AGRI | 23.7 | - |
| 10 | MEDIA | 22.1 | - |
| 11 | PROP | 19.6 | - |
| 12 | COMM | 18.5 | - |
| 13 | CONMAT | 17.3 | - |
| 14 | INSUR | 11.0 | - |
| 15 | HELTH | 7.7 | - |
| 16 | TRANS | 2.1 | - |
| 17 | FIN | -7.0 | - |

## References

- XAUUSD: 3533.199951171875 (2026-12-30) d1 -0.87% mom6m -14.361204549322471
- MAI: 205.4 (2026-12-29) d1 +0.45% mom6m -6.59 [data/mai.csv (siamchart EOD)]
- USDTHB: 33.970001 (2026-12-29) d1 -0.12% mom6m 0.65 [data/usd_thb.csv]
