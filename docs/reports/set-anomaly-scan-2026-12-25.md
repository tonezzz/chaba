# SET anomaly scan — 2026-12-25

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-25.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -6.7%, mom12 16.4%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -6.04%, USDTHB mom6m 0.95%)
- day stats: 102 up / 115 down / 12 flat, median -0.00%, mean +0.59% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | EMC | +100.0 | CONS (1/17,T) | -0.0 | -50.0 | dead_cat |
| 2 | THRE | +28.6 | INSUR (15/17,-) | 21.6 | 21.6 | sector_laggard |
| 3 | TRC | +12.0 | CONS (1/17,T) | -51.7 | -46.2 | dead_cat |
| 4 | RS | +8.3 | COMM (12/17,-) | -7.1 | -31.6 | dead_cat |
| 5 | JTS | +5.5 | ICT (10/17,-) | -73.2 | -69.6 | dead_cat |
| 6 | BYD | +5.4 | FIN (17/17,-) | -20.4 | -37.1 | dead_cat |
| 7 | SOLAR | +5.1 | CONS (1/17,T) | 70.8 | 105.0 | continuation |
| 8 | JAS | +3.8 | ICT (10/17,-) | -53.0 | -60.7 | dead_cat |
| 9 | DELTA | +3.5 | ETRON (2/17,T) | -43.1 | -1.0 | dead_cat |
| 10 | PLAT | +3.1 | PROP (11/17,-) | 33.9 | 50.9 | sector_laggard |
| 11 | KCE | +3.0 | ETRON (2/17,T) | 56.8 | 190.7 | continuation |
| 12 | RPC | +2.6 | ENERG (4/17,T) | 11.1 | 48.1 | continuation |
| 13 | SCN | +2.6 | ENERG (4/17,T) | -7.0 | -2.4 | dead_cat |
| 14 | MIDA | +2.5 | COMM (12/17,-) | 17.1 | 95.2 | sector_laggard |
| 15 | BLAND | +2.2 | PROP (11/17,-) | 6.8 | 6.8 | sector_laggard |
| 16 | MCOT | +2.0 | MEDIA (9/17,-) | -29.8 | 24.2 | dead_cat |
| 17 | SPCG | +1.9 | ENERG (4/17,T) | 8.8 | 10.6 | continuation |
| 18 | TYCN | +1.9 | STEEL (None/17,-) | -4.7 | -1.2 | dead_cat |
| 19 | KYE | +1.8 | HOME (None/17,-) | -5.9 | 5.1 | dead_cat |
| 20 | SYNTEC | +1.7 | CONS (1/17,T) | 5.4 | 7.3 | continuation |
| 21 | AURA | +1.6 | FASHION (None/17,-) | -12.1 | -14.0 | dead_cat |
| 22 | GGC | +1.6 | PETRO (3/17,T) | 85.6 | 87.8 | continuation |
| 23 | HANA | +1.3 | ETRON (2/17,T) | 20.8 | 184.9 | continuation |
| 24 | TPIPL | +1.3 | CONMAT (13/17,-) | -4.9 | 11.6 | dead_cat |
| 25 | AJ | +1.0 | PKG (None/17,-) | -29.1 | 18.0 | dead_cat |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | FNS | -9.3 | FIN (17/17,-) | -29.1 | -54.1 | breakdown |
| 2 | SUPER | -8.3 | ENERG (4/17,T) | -15.4 | 10.0 | breakdown |
| 3 | MJD | -6.2 | PROP (11/17,-) | -9.1 | -14.3 | breakdown |
| 4 | ESTAR | -4.3 | PROP (11/17,-) | -0.0 | 10.0 | pullback |
| 5 | BGRIM | -2.3 | ENERG (4/17,T) | 9.6 | 37.6 | pullback |
| 6 | TPIPP | -2.1 | ENERG (4/17,T) | -22.2 | -24.3 | breakdown |
| 7 | LPN | -2.1 | PROP (11/17,-) | -9.7 | -11.9 | breakdown |
| 8 | AI | -1.8 | ENERG (4/17,T) | 13.8 | 10.0 | pullback |
| 9 | EPG | -1.5 | CONMAT (13/17,-) | -11.3 | 75.9 | breakdown |
| 10 | BCP | -1.5 | ENERG (4/17,T) | 16.4 | 43.3 | pullback |
| 11 | OSP | -1.5 | FOOD (6/17,T) | 25.3 | 32.8 | pullback |
| 12 | GPSC | -1.4 | ENERG (4/17,T) | 9.9 | 39.6 | pullback |
| 13 | TFG | -1.4 | FOOD (6/17,T) | 6.7 | 112.8 | pullback |
| 14 | GUNKUL | -1.4 | ENERG (4/17,T) | 7.1 | 119.8 | pullback |
| 15 | BTG | -1.4 | FOOD (6/17,T) | 5.5 | 22.7 | pullback |
| 16 | WORK | -1.4 | MEDIA (9/17,-) | -18.4 | -24.9 | breakdown |
| 17 | PRM | -1.4 | TRANS (16/17,-) | -1.8 | 38.2 | breakdown |
| 18 | IVL | -1.3 | PETRO (3/17,T) | 0.9 | 48.0 | pullback |
| 19 | STECON | -1.3 | CONS (1/17,T) | -18.7 | 178.9 | breakdown |
| 20 | WHAUP | -1.3 | ENERG (4/17,T) | -6.7 | 32.2 | breakdown |
| 21 | BCPG | -1.2 | ENERG (4/17,T) | -10.2 | -2.9 | breakdown |
| 22 | CK | -1.1 | CONS (1/17,T) | -14.9 | 45.8 | breakdown |
| 23 | PLANB | -1.1 | MEDIA (9/17,-) | 75.8 | 77.6 | pullback |
| 24 | PTTGC | -1.1 | PETRO (3/17,T) | 9.3 | 83.0 | pullback |
| 25 | Q-CON | -1.1 | CONMAT (13/17,-) | -10.3 | -12.4 | breakdown |

## Phenotype mix (top gainers)

continuation=7 dead_cat=14 sector_laggard=4 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-energ` (sector-momfit-cluster): 11 momentum-fit (mom6>0) gainer-entries (8 distinct symbols) in sector ENERG across 4 runs since 2026-12-18
- `sector-trans` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (4 distinct symbols) in sector TRANS across 3 runs since 2026-12-18
- `sector-bank` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (6 distinct symbols) in sector BANK across 3 runs since 2026-12-18
- `sector-food` (sector-momfit-cluster): 7 momentum-fit (mom6>0) gainer-entries (4 distinct symbols) in sector FOOD across 4 runs since 2026-12-18
- `sector-prop` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainer-entries (5 distinct symbols) in sector PROP across 4 runs since 2026-12-18
- `sector-cons` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector CONS across 4 runs since 2026-12-18
- `sector-etron` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector ETRON across 2 runs since 2026-12-18
- `sector-comm` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector COMM across 4 runs since 2026-12-18
- `sector-fin` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector FIN across 2 runs since 2026-12-18

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 105.8 | top |
| 2 | ETRON | 93.5 | top |
| 3 | PETRO | 66.6 | top |
| 4 | ENERG | 51.3 | top |
| 5 | BANK | 34.9 | top |
| 6 | FOOD | 33.9 | top |
| 7 | TOURISM | 28.2 | - |
| 8 | AGRI | 26.7 | - |
| 9 | MEDIA | 24.5 | - |
| 10 | ICT | 24.4 | - |
| 11 | PROP | 19.2 | - |
| 12 | COMM | 18.8 | - |
| 13 | CONMAT | 18.5 | - |
| 14 | HELTH | 10.4 | - |
| 15 | INSUR | 9.3 | - |
| 16 | TRANS | 0.0 | - |
| 17 | FIN | -3.5 | - |

## References

- XAUUSD: 3646.699951171875 (2026-12-24) d1 +0.78% mom6m -9.71056378357591
- MAI: 205.96 (2026-12-24) d1 +0.66% mom6m -6.04 [data/mai.csv (siamchart EOD)]
- USDTHB: 33.880001 (2026-12-24) d1 -0.47% mom6m 0.95 [data/usd_thb.csv]
