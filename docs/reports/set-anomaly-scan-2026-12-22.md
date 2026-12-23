# SET anomaly scan — 2026-12-22

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-22.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -8.4%, mom12 13.9%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -5.24%, USDTHB mom6m 2.06%)
- day stats: 128 up / 94 down / 7 flat, median +0.00%, mean -0.09% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +28.6 | INSUR (15/17,-) | 25.0 | 15.4 | sector_laggard |
| 2 | TFI | +25.0 | PKG (None/17,-) | 25.0 | 0.0 | sector_laggard |
| 3 | STPI | +4.7 | CONS (1/17,T) | -20.7 | 13.3 | dead_cat |
| 4 | VNG | +3.5 | CONMAT (12/17,-) | -4.3 | -1.1 | dead_cat |
| 5 | AMATA | +3.2 | PROP (11/17,-) | -4.4 | 55.4 | dead_cat |
| 6 | SOLAR | +3.1 | CONS (1/17,T) | 37.5 | 57.1 | continuation |
| 7 | RCL | +3.0 | TRANS (16/17,-) | 28.5 | 51.1 | sector_laggard |
| 8 | BBL | +2.8 | BANK (5/17,T) | 4.6 | 13.3 | continuation |
| 9 | PRM | +2.5 | TRANS (16/17,-) | 3.4 | 42.6 | sector_laggard |
| 10 | BLAND | +2.2 | PROP (11/17,-) | 6.8 | 6.8 | sector_laggard |
| 11 | TU | +2.2 | FOOD (6/17,T) | 25.7 | 11.8 | continuation |
| 12 | JMT | +2.0 | FIN (17/17,-) | -13.3 | 3.1 | dead_cat |
| 13 | TTA | +1.8 | TRANS (16/17,-) | -5.0 | 3.6 | dead_cat |
| 14 | ASP | +1.7 | FIN (17/17,-) | 10.4 | 14.7 | sector_laggard |
| 15 | BLA | +1.7 | INSUR (15/17,-) | -12.6 | 8.3 | dead_cat |
| 16 | STA | +1.6 | AGRI (8/17,-) | -1.6 | 57.6 | dead_cat |
| 17 | STECON | +1.6 | CONS (1/17,T) | -9.8 | 164.4 | dead_cat |
| 18 | AH | +1.6 | AUTO (None/17,-) | 13.6 | 29.3 | sector_laggard |
| 19 | WHAUP | +1.6 | ENERG (4/17,T) | -3.8 | 45.5 | dead_cat |
| 20 | TTB | +1.6 | BANK (5/17,T) | 8.3 | 32.0 | continuation |
| 21 | SAPPE | +1.6 | FOOD (6/17,T) | 9.0 | 2.2 | continuation |
| 22 | MBK | +1.5 | PROP (11/17,-) | 8.8 | 17.6 | sector_laggard |
| 23 | KTC | +1.4 | FIN (17/17,-) | 16.7 | 27.1 | sector_laggard |
| 24 | DOHOME | +1.2 | COMM (13/17,-) | -3.0 | -13.8 | dead_cat |
| 25 | KBANK | +1.2 | BANK (5/17,T) | 20.4 | 30.5 | continuation |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | EMC | -50.0 | CONS (1/17,T) | -50.0 | -66.7 | breakdown |
| 2 | PLE | -20.0 | CONS (1/17,T) | -55.6 | -76.5 | breakdown |
| 3 | GJS | -11.1 | STEEL (None/17,-) | -42.9 | -33.3 | breakdown |
| 4 | MONO | -9.1 | MEDIA (10/17,-) | -67.7 | -76.0 | breakdown |
| 5 | SUPER | -8.3 | ENERG (4/17,T) | -15.4 | 10.0 | breakdown |
| 6 | FNS | -7.4 | FIN (17/17,-) | -53.7 | -71.3 | breakdown |
| 7 | JTS | -4.6 | ICT (9/17,-) | -75.5 | -73.4 | breakdown |
| 8 | ESTAR | -4.3 | PROP (11/17,-) | -0.0 | 15.8 | pullback |
| 9 | S | -3.9 | PROP (11/17,-) | 0.0 | -3.9 | pullback |
| 10 | MJD | -3.9 | PROP (11/17,-) | -16.7 | -32.4 | breakdown |
| 11 | BYD | -3.5 | FIN (17/17,-) | -42.9 | -47.2 | breakdown |
| 12 | ITD | -3.2 | CONS (1/17,T) | -14.3 | 11.1 | breakdown |
| 13 | SMT | -2.8 | ETRON (2/17,T) | 63.3 | 371.8 | pullback |
| 14 | DELTA | -1.9 | ETRON (2/17,T) | -49.7 | -14.1 | breakdown |
| 15 | IVL | -1.7 | PETRO (3/17,T) | 5.7 | 50.0 | pullback |
| 16 | MCOT | -1.5 | MEDIA (10/17,-) | -29.6 | 17.3 | breakdown |
| 17 | SINGER | -1.4 | COMM (13/17,-) | 16.4 | 104.8 | pullback |
| 18 | ONEE | -1.4 | MEDIA (10/17,-) | 2.1 | 31.2 | pullback |
| 19 | CRC | -1.3 | COMM (13/17,-) | 34.5 | 44.4 | pullback |
| 20 | JMART | -1.3 | ICT (9/17,-) | 0.2 | 25.3 | pullback |
| 21 | SAMTEL | -1.3 | ICT (9/17,-) | -3.8 | -21.0 | breakdown |
| 22 | KCE | -1.3 | ETRON (2/17,T) | 64.3 | 172.0 | pullback |
| 23 | TSTH | -1.2 | STEEL (None/17,-) | -10.2 | 17.9 | breakdown |
| 24 | PLAT | -1.2 | PROP (11/17,-) | 40.0 | 40.0 | pullback |
| 25 | AURA | -1.2 | FASHION (None/17,-) | -12.0 | -14.4 | breakdown |

## Phenotype mix (top gainers)

continuation=6 dead_cat=10 sector_laggard=9 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-trans` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainers in sector TRANS across 2 runs since 2026-12-15
- `sector-bank` (sector-momfit-cluster): 5 momentum-fit (mom6>0) gainers in sector BANK across 2 runs since 2026-12-15
- `sector-food` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector FOOD across 2 runs since 2026-12-15

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 97.5 | top |
| 2 | ETRON | 79.1 | top |
| 3 | PETRO | 69.0 | top |
| 4 | ENERG | 51.4 | top |
| 5 | BANK | 34.3 | top |
| 6 | FOOD | 30.8 | top |
| 7 | TOURISM | 26.9 | - |
| 8 | AGRI | 26.1 | - |
| 9 | ICT | 21.6 | - |
| 10 | MEDIA | 20.0 | - |
| 11 | PROP | 19.7 | - |
| 12 | CONMAT | 17.0 | - |
| 13 | COMM | 16.8 | - |
| 14 | HELTH | 9.3 | - |
| 15 | INSUR | 6.5 | - |
| 16 | TRANS | -0.4 | - |
| 17 | FIN | -5.8 | - |

## References

- XAUUSD: 3594.800048828125 (2026-12-22) d1 -1.13% mom6m -11.186877109977278
- MAI: 206.03 (2026-12-21) d1 +0.55% mom6m -5.24 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.150002 (2026-12-21) d1 -0.20% mom6m 2.06 [data/usd_thb.csv]
