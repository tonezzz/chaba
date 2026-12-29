# SET anomaly scan — 2026-12-29

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-29.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -3.6%, mom12 18.5%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -6.75%, USDTHB mom6m 0.98%)
- day stats: 160 up / 66 down / 3 flat, median +0.55%, mean +0.67% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +28.6 | INSUR (14/17,-) | 21.6 | 21.6 | sector_laggard |
| 2 | GJS | +12.5 | STEEL (None/17,-) | -35.7 | -25.0 | dead_cat |
| 3 | VGI | +7.3 | MEDIA (7/17,-) | -0.0 | -12.0 | dead_cat |
| 4 | PLAT | +5.4 | PROP (12/17,-) | 43.1 | 66.0 | sector_laggard |
| 5 | BJC | +4.7 | COMM (11/17,-) | 58.2 | 45.7 | sector_laggard |
| 6 | MAJOR | +3.8 | MEDIA (7/17,-) | 44.1 | 50.8 | sector_laggard |
| 7 | BEAUTY | +3.7 | COMM (11/17,-) | -22.2 | -42.9 | dead_cat |
| 8 | SPRC | +3.6 | ENERG (4/17,T) | 83.8 | 133.0 | continuation |
| 9 | PLANB | +3.0 | MEDIA (7/17,-) | 82.4 | 86.0 | sector_laggard |
| 10 | CRC | +3.0 | COMM (11/17,-) | 34.6 | 64.2 | sector_laggard |
| 11 | EA | +2.9 | ENERG (4/17,T) | -4.7 | 6.7 | dead_cat |
| 12 | ICHI | +2.8 | FOOD (5/17,T) | 22.2 | 33.1 | continuation |
| 13 | CENTEL | +2.8 | TOURISM (8/17,-) | 25.1 | 49.2 | sector_laggard |
| 14 | AWC | +2.7 | PROP (12/17,-) | 18.7 | 53.5 | sector_laggard |
| 15 | PTTGC | +2.7 | PETRO (3/17,T) | 19.1 | 94.4 | continuation |
| 16 | BAY | +2.5 | BANK (6/17,T) | 6.8 | 65.0 | continuation |
| 17 | CHG | +2.5 | HELTH (15/17,-) | 7.9 | 6.5 | sector_laggard |
| 18 | PRM | +2.5 | TRANS (16/17,-) | 1.8 | 47.3 | sector_laggard |
| 19 | HANA | +2.5 | ETRON (2/17,T) | 26.1 | 183.8 | continuation |
| 20 | KKP | +2.3 | BANK (6/17,T) | 16.9 | 66.8 | continuation |
| 21 | TTB | +2.3 | BANK (6/17,T) | 11.7 | 36.7 | continuation |
| 22 | OSP | +2.3 | FOOD (5/17,T) | 20.1 | 28.5 | continuation |
| 23 | RCL | +2.2 | TRANS (16/17,-) | 30.3 | 57.4 | sector_laggard |
| 24 | KCE | +2.1 | ETRON (2/17,T) | 65.1 | 194.3 | continuation |
| 25 | TFG | +2.1 | FOOD (5/17,T) | 3.8 | 118.1 | continuation |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | TFI | -20.0 | PKG (None/17,-) | -20.0 | -20.0 | breakdown |
| 2 | SOLAR | -7.1 | CONS (1/17,T) | 77.3 | 85.7 | pullback |
| 3 | BWG | -6.2 | PROF (None/17,-) | -48.3 | -40.0 | breakdown |
| 4 | FNS | -4.9 | FIN (17/17,-) | -27.8 | -54.1 | breakdown |
| 5 | MONO | -3.2 | MEDIA (7/17,-) | -64.3 | -74.6 | breakdown |
| 6 | MJD | -3.1 | PROP (12/17,-) | -6.1 | -13.9 | breakdown |
| 7 | BYD | -2.5 | FIN (17/17,-) | -20.4 | -33.9 | breakdown |
| 8 | MIDA | -2.4 | COMM (11/17,-) | -9.1 | 100.0 | breakdown |
| 9 | JAS | -1.9 | ICT (10/17,-) | -53.6 | -60.9 | breakdown |
| 10 | SAMART | -1.9 | ICT (10/17,-) | -1.3 | -3.1 | breakdown |
| 11 | TNITY | -1.7 | FIN (17/17,-) | -8.8 | 10.7 | breakdown |
| 12 | NOBLE | -1.6 | PROP (12/17,-) | -27.0 | -41.7 | breakdown |
| 13 | QH | -1.5 | PROP (12/17,-) | -3.7 | 1.6 | breakdown |
| 14 | MOSHI | -1.2 | COMM (11/17,-) | -12.1 | -2.7 | breakdown |
| 15 | PSH | -1.1 | PROP (12/17,-) | 3.0 | -4.4 | pullback |
| 16 | TKN | -1.1 | FOOD (5/17,T) | 32.0 | 30.7 | pullback |
| 17 | BEC | -1.1 | MEDIA (7/17,-) | -11.5 | -6.8 | breakdown |
| 18 | INOX | -1.1 | STEEL (None/17,-) | -14.4 | 894.4 | breakdown |
| 19 | CKP | -0.9 | ENERG (4/17,T) | -7.6 | -5.2 | breakdown |
| 20 | DCC | -0.8 | CONMAT (13/17,-) | -12.4 | -0.8 | breakdown |
| 21 | AURA | -0.8 | FASHION (None/17,-) | -10.9 | -14.1 | breakdown |
| 22 | ACE | -0.8 | ENERG (4/17,T) | -1.6 | -2.3 | breakdown |
| 23 | BGC | -0.8 | PKG (None/17,-) | -25.4 | 35.2 | breakdown |
| 24 | ONEE | -0.7 | MEDIA (7/17,-) | -0.7 | 32.1 | breakdown |
| 25 | TQM | -0.7 | INSUR (14/17,-) | 9.9 | 38.4 | pullback |

## Phenotype mix (top gainers)

continuation=10 dead_cat=4 sector_laggard=11 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-energ` (sector-momfit-cluster): 12 momentum-fit (mom6>0) gainer-entries (7 distinct symbols) in sector ENERG across 5 runs since 2026-12-22
- `sector-food` (sector-momfit-cluster): 10 momentum-fit (mom6>0) gainer-entries (6 distinct symbols) in sector FOOD across 5 runs since 2026-12-22
- `sector-bank` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainer-entries (6 distinct symbols) in sector BANK across 3 runs since 2026-12-22
- `sector-prop` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainer-entries (7 distinct symbols) in sector PROP across 6 runs since 2026-12-22
- `sector-trans` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector TRANS across 4 runs since 2026-12-22
- `sector-cons` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector CONS across 5 runs since 2026-12-22
- `sector-comm` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector COMM across 4 runs since 2026-12-22
- `sector-etron` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector ETRON across 2 runs since 2026-12-22
- `sector-petro` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector PETRO across 3 runs since 2026-12-22
- `sector-fin` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector FIN across 2 runs since 2026-12-22
- `sector-auto` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector AUTO across 3 runs since 2026-12-22
- `sector-media` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector MEDIA across 2 runs since 2026-12-22

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 107.3 | top |
| 2 | ETRON | 97.6 | top |
| 3 | PETRO | 76.5 | top |
| 4 | ENERG | 53.5 | top |
| 5 | FOOD | 36.8 | top |
| 6 | BANK | 36.7 | top |
| 7 | MEDIA | 32.3 | - |
| 8 | TOURISM | 30.1 | - |
| 9 | AGRI | 27.9 | - |
| 10 | ICT | 24.9 | - |
| 11 | COMM | 22.3 | - |
| 12 | PROP | 21.7 | - |
| 13 | CONMAT | 20.5 | - |
| 14 | INSUR | 10.5 | - |
| 15 | HELTH | 9.5 | - |
| 16 | TRANS | 2.9 | - |
| 17 | FIN | -3.3 | - |

## References

- XAUUSD: 3603.5 (2026-12-29) d1 +0.01% mom6m -11.730842489703386
- MAI: 204.49 (2026-12-28) d1 -0.68% mom6m -6.75 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.009998 (2026-12-28) d1 +0.03% mom6m 0.98 [data/usd_thb.csv]
