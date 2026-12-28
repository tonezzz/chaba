# SET anomaly scan — 2026-12-28

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-28.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -6.7%, mom12 15.7%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -5.75%, USDTHB mom6m 1.13%)
- day stats: 97 up / 126 down / 6 flat, median -0.00%, mean +0.13% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +28.6 | INSUR (14/17,-) | 25.0 | 21.6 | sector_laggard |
| 2 | PLE | +25.0 | CONS (1/17,T) | -44.4 | -72.2 | dead_cat |
| 3 | TFI | +25.0 | PKG (None/17,-) | 25.0 | 0.0 | sector_laggard |
| 4 | MJD | +6.7 | PROP (12/17,-) | -8.6 | -13.5 | dead_cat |
| 5 | EA | +5.3 | ENERG (4/17,T) | -9.7 | 4.5 | dead_cat |
| 6 | FNS | +5.1 | FIN (17/17,-) | -24.1 | -52.3 | dead_cat |
| 7 | IRPC | +2.8 | ENERG (4/17,T) | 28.2 | 118.0 | continuation |
| 8 | BYD | +2.6 | FIN (17/17,-) | -16.7 | -32.2 | dead_cat |
| 9 | NEX | +2.5 | AUTO (None/17,-) | -18.8 | -26.8 | dead_cat |
| 10 | RPC | +2.5 | ENERG (4/17,T) | 17.1 | 57.7 | continuation |
| 11 | SOLAR | +2.4 | CONS (1/17,T) | 90.9 | 110.0 | continuation |
| 12 | PRM | +2.3 | TRANS (16/17,-) | -1.8 | 41.4 | dead_cat |
| 13 | TPIPP | +2.2 | ENERG (4/17,T) | -20.5 | -21.3 | dead_cat |
| 14 | TRU | +2.1 | AUTO (None/17,-) | 1.0 | 2.1 | sector_laggard |
| 15 | SAMTEL | +2.0 | ICT (9/17,-) | 2.6 | -21.6 | sector_laggard |
| 16 | TOP | +1.9 | ENERG (4/17,T) | 18.3 | 54.3 | continuation |
| 17 | IVL | +1.8 | PETRO (3/17,T) | 4.1 | 51.7 | continuation |
| 18 | SPRC | +1.6 | ENERG (4/17,T) | 78.7 | 125.0 | continuation |
| 19 | VNG | +1.6 | CONMAT (13/17,-) | 0.5 | 5.6 | sector_laggard |
| 20 | PSL | +1.6 | TRANS (16/17,-) | 25.1 | 32.5 | sector_laggard |
| 21 | CPN | +1.5 | PROP (12/17,-) | 1.5 | 23.9 | sector_laggard |
| 22 | SAMART | +1.5 | ICT (9/17,-) | -1.3 | 2.5 | dead_cat |
| 23 | GFPT | +1.5 | AGRI (8/17,-) | 10.5 | -5.0 | sector_laggard |
| 24 | TU | +1.4 | FOOD (6/17,T) | 28.3 | 14.2 | continuation |
| 25 | PTTGC | +1.4 | PETRO (3/17,T) | 12.4 | 85.5 | continuation |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | GJS | -11.1 | STEEL (None/17,-) | -38.5 | -27.3 | breakdown |
| 2 | RS | -7.7 | COMM (11/17,-) | -14.3 | -36.8 | breakdown |
| 3 | TRC | -7.1 | CONS (1/17,T) | -55.2 | -52.7 | breakdown |
| 4 | JTS | -6.4 | ICT (9/17,-) | -73.8 | -76.7 | breakdown |
| 5 | DEMCO | -5.5 | CONS (1/17,T) | 17.2 | 23.2 | pullback |
| 6 | VIBHA | -3.9 | HELTH (15/17,-) | -8.1 | -7.4 | breakdown |
| 7 | JAS | -3.6 | ICT (9/17,-) | -53.9 | -62.4 | breakdown |
| 8 | MONO | -3.1 | MEDIA (10/17,-) | -64.8 | -75.0 | breakdown |
| 9 | ERW | -2.5 | TOURISM (7/17,-) | 4.0 | 36.8 | pullback |
| 10 | DOHOME | -2.5 | COMM (11/17,-) | -7.1 | -9.8 | breakdown |
| 11 | BGRIM | -2.4 | ENERG (4/17,T) | 7.0 | 25.2 | pullback |
| 12 | VGI | -2.4 | MEDIA (10/17,-) | -10.9 | -21.2 | breakdown |
| 13 | HANA | -2.2 | ETRON (2/17,T) | 11.4 | 170.1 | pullback |
| 14 | SMT | -2.1 | ETRON (2/17,T) | 43.5 | 402.8 | pullback |
| 15 | BLAND | -2.1 | PROP (12/17,-) | 4.5 | 7.0 | pullback |
| 16 | ONEE | -2.1 | MEDIA (10/17,-) | -0.0 | 31.8 | pullback |
| 17 | AMATA | -2.0 | PROP (12/17,-) | -7.7 | 53.8 | breakdown |
| 18 | S | -2.0 | PROP (12/17,-) | 0.0 | -2.0 | pullback |
| 19 | STECON | -2.0 | CONS (1/17,T) | -19.0 | 178.5 | breakdown |
| 20 | FORTH | -1.9 | ICT (9/17,-) | -35.2 | 55.8 | breakdown |
| 21 | GGC | -1.9 | PETRO (3/17,T) | 81.1 | 89.8 | pullback |
| 22 | CHG | -1.9 | HELTH (15/17,-) | 4.6 | 3.2 | pullback |
| 23 | AAV | -1.8 | TRANS (16/17,-) | -49.5 | -50.0 | breakdown |
| 24 | GBX | -1.8 | FIN (17/17,-) | 0.0 | 9.8 | pullback |
| 25 | NNCL | -1.7 | PROP (12/17,-) | 3.6 | 16.7 | pullback |

## Phenotype mix (top gainers)

continuation=8 dead_cat=9 sector_laggard=8 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-energ` (sector-momfit-cluster): 15 momentum-fit (mom6>0) gainer-entries (9 distinct symbols) in sector ENERG across 5 runs since 2026-12-21
- `sector-trans` (sector-momfit-cluster): 9 momentum-fit (mom6>0) gainer-entries (4 distinct symbols) in sector TRANS across 4 runs since 2026-12-21
- `sector-food` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (4 distinct symbols) in sector FOOD across 5 runs since 2026-12-21
- `sector-bank` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainer-entries (6 distinct symbols) in sector BANK across 3 runs since 2026-12-21
- `sector-prop` (sector-momfit-cluster): 7 momentum-fit (mom6>0) gainer-entries (6 distinct symbols) in sector PROP across 5 runs since 2026-12-21
- `sector-cons` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector CONS across 5 runs since 2026-12-21
- `sector-etron` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector ETRON across 2 runs since 2026-12-21
- `sector-comm` (sector-momfit-cluster): 4 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector COMM across 4 runs since 2026-12-21
- `sector-fin` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector FIN across 2 runs since 2026-12-21
- `sector-auto` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (2 distinct symbols) in sector AUTO across 3 runs since 2026-12-21
- `sector-petro` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainer-entries (3 distinct symbols) in sector PETRO across 2 runs since 2026-12-21

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 105.4 | top |
| 2 | ETRON | 88.1 | top |
| 3 | PETRO | 69.8 | top |
| 4 | ENERG | 51.4 | top |
| 5 | BANK | 34.7 | top |
| 6 | FOOD | 33.1 | top |
| 7 | TOURISM | 27.2 | - |
| 8 | AGRI | 27.2 | - |
| 9 | ICT | 22.6 | - |
| 10 | MEDIA | 22.5 | - |
| 11 | COMM | 19.8 | - |
| 12 | PROP | 19.7 | - |
| 13 | CONMAT | 18.4 | - |
| 14 | INSUR | 9.3 | - |
| 15 | HELTH | 8.4 | - |
| 16 | TRANS | -0.1 | - |
| 17 | FIN | -4.5 | - |

## References

- XAUUSD: 3600.60009765625 (2026-12-28) d1 -1.26% mom6m -10.843132409155631
- MAI: 205.88 (2026-12-25) d1 -0.04% mom6m -5.75 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.0 (2026-12-27) d1 -0.06% mom6m 1.13 [data/usd_thb.csv]
