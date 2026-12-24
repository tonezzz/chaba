# SET anomaly scan — 2026-12-24

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-24.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -7.6%, mom12 15.0%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -5.91%, USDTHB mom6m 2.49%)
- day stats: 123 up / 95 down / 11 flat, median +0.00%, mean +0.56% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | BYD | +32.1 | FIN (17/17,-) | -22.9 | -30.2 | dead_cat |
| 2 | FNS | +30.3 | FIN (17/17,-) | -17.3 | -50.0 | dead_cat |
| 3 | THRE | +28.6 | INSUR (15/17,-) | 21.6 | 18.4 | sector_laggard |
| 4 | EA | +19.8 | ENERG (4/17,T) | -12.5 | 2.3 | dead_cat |
| 5 | MONO | +18.5 | MEDIA (9/17,-) | -64.4 | -74.2 | dead_cat |
| 6 | GJS | +12.5 | STEEL (None/17,-) | -30.8 | -25.0 | dead_cat |
| 7 | SOLAR | +11.4 | CONS (1/17,T) | 69.6 | 77.3 | continuation |
| 8 | SUPER | +9.1 | ENERG (4/17,T) | -7.7 | 20.0 | dead_cat |
| 9 | TRC | +8.7 | CONS (1/17,T) | -56.9 | -53.7 | dead_cat |
| 10 | NEX | +8.1 | AUTO (None/17,-) | -20.8 | -25.9 | dead_cat |
| 11 | NRF | +5.6 | FOOD (6/17,T) | -24.0 | -53.7 | dead_cat |
| 12 | ESTAR | +4.5 | PROP (11/17,-) | 4.5 | 15.0 | sector_laggard |
| 13 | JAS | +3.9 | ICT (10/17,-) | -56.2 | -61.6 | dead_cat |
| 14 | SAPPE | +3.7 | FOOD (6/17,T) | 13.0 | 8.5 | continuation |
| 15 | GBX | +3.6 | FIN (17/17,-) | 1.8 | 7.5 | sector_laggard |
| 16 | ITD | +3.5 | CONS (1/17,T) | -16.7 | 11.1 | dead_cat |
| 17 | FORTH | +3.0 | ICT (10/17,-) | -29.1 | 56.8 | dead_cat |
| 18 | DELTA | +2.8 | ETRON (2/17,T) | -47.0 | -7.8 | dead_cat |
| 19 | UV | +2.6 | PROP (11/17,-) | -7.1 | -8.1 | dead_cat |
| 20 | TOP | +2.4 | ENERG (4/17,T) | 18.0 | 46.9 | continuation |
| 21 | VNG | +2.2 | CONMAT (12/17,-) | -1.6 | 3.9 | dead_cat |
| 22 | OR | +2.1 | ENERG (4/17,T) | 0.4 | -6.4 | continuation |
| 23 | CRC | +2.0 | COMM (13/17,-) | 30.4 | 53.8 | sector_laggard |
| 24 | PLANB | +1.9 | MEDIA (9/17,-) | 73.6 | 82.2 | sector_laggard |
| 25 | SPCG | +1.9 | ENERG (4/17,T) | 7.3 | 11.8 | continuation |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | EMC | -50.0 | CONS (1/17,T) | -50.0 | -75.0 | breakdown |
| 2 | TFI | -20.0 | PKG (None/17,-) | -0.0 | -20.0 | pullback |
| 3 | PLE | -20.0 | CONS (1/17,T) | -60.0 | -77.8 | breakdown |
| 4 | BWG | -11.1 | PROF (None/17,-) | -46.7 | -40.7 | breakdown |
| 5 | MJD | -3.0 | PROP (11/17,-) | 3.2 | -13.5 | pullback |
| 6 | MIDA | -2.4 | COMM (13/17,-) | 11.1 | 100.0 | pullback |
| 7 | GST | -2.0 | ICT (10/17,-) | None | None | unknown |
| 8 | MDX | -2.0 | ENERG (4/17,T) | 16.8 | 19.7 | pullback |
| 9 | TNITY | -1.7 | FIN (17/17,-) | -8.0 | 10.6 | breakdown |
| 10 | AURA | -1.6 | FASHION (None/17,-) | -14.8 | -14.2 | breakdown |
| 11 | RBF | -1.6 | FOOD (6/17,T) | 3.8 | 52.5 | pullback |
| 12 | SINGER | -1.5 | COMM (13/17,-) | 15.5 | 99.0 | pullback |
| 13 | KYE | -1.4 | HOME (None/17,-) | -7.2 | 2.5 | breakdown |
| 14 | BTG | -1.4 | FOOD (6/17,T) | 5.4 | 22.3 | pullback |
| 15 | WORK | -1.4 | MEDIA (9/17,-) | -17.2 | -23.8 | breakdown |
| 16 | TPIPL | -1.3 | CONMAT (12/17,-) | -3.8 | 11.8 | breakdown |
| 17 | TYCN | -1.2 | STEEL (None/17,-) | -8.0 | -3.6 | breakdown |
| 18 | ICHI | -1.2 | FOOD (6/17,T) | 19.8 | 29.4 | pullback |
| 19 | OSP | -1.2 | FOOD (6/17,T) | 28.8 | 28.8 | pullback |
| 20 | KK | -1.2 | UNKNOWN (None/17,-) | -20.2 | -8.8 | breakdown |
| 21 | EGCO | -1.1 | ENERG (4/17,T) | 6.5 | 14.5 | pullback |
| 22 | SYNTEC | -1.1 | CONS (1/17,T) | 4.2 | 4.8 | pullback |
| 23 | HANA | -1.1 | ETRON (2/17,T) | 18.4 | 174.2 | pullback |
| 24 | JTS | -1.1 | ICT (10/17,-) | -75.2 | -72.5 | breakdown |
| 25 | AMATA | -1.0 | PROP (11/17,-) | -8.0 | 52.5 | breakdown |

## Phenotype mix (top gainers)

continuation=5 dead_cat=15 sector_laggard=5 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-energ` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainers in sector ENERG across 3 runs since 2026-12-17
- `sector-trans` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainers in sector TRANS across 3 runs since 2026-12-17
- `sector-bank` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainers in sector BANK across 3 runs since 2026-12-17
- `sector-food` (sector-momfit-cluster): 7 momentum-fit (mom6>0) gainers in sector FOOD across 4 runs since 2026-12-17
- `sector-insur` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainers in sector INSUR across 4 runs since 2026-12-17
- `sector-prop` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainers in sector PROP across 3 runs since 2026-12-17
- `sector-comm` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector COMM across 3 runs since 2026-12-17
- `sector-cons` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector CONS across 3 runs since 2026-12-17
- `sector-fin` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector FIN across 2 runs since 2026-12-17

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 98.7 | top |
| 2 | ETRON | 85.0 | top |
| 3 | PETRO | 66.8 | top |
| 4 | ENERG | 51.2 | top |
| 5 | BANK | 34.4 | top |
| 6 | FOOD | 31.4 | top |
| 7 | TOURISM | 28.8 | - |
| 8 | AGRI | 25.4 | - |
| 9 | MEDIA | 24.9 | - |
| 10 | ICT | 24.7 | - |
| 11 | PROP | 18.4 | - |
| 12 | CONMAT | 18.0 | - |
| 13 | COMM | 17.4 | - |
| 14 | HELTH | 10.5 | - |
| 15 | INSUR | 7.9 | - |
| 16 | TRANS | -0.9 | - |
| 17 | FIN | -4.4 | - |

## References

- XAUUSD: 3654.89990234375 (2026-12-24) d1 +1.00% mom6m -9.507539411342359
- MAI: 204.6 (2026-12-23) d1 -0.45% mom6m -5.91 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.189999 (2026-12-18) d1 +0.47% mom6m 2.49 [data/usd_thb.csv]
