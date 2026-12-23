# SET anomaly scan — 2026-12-23

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-23.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -8.4%, mom12 14.0%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -5.76%, USDTHB mom6m 1.43%)
- day stats: 116 up / 109 down / 4 flat, median +0.00%, mean +0.12% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +28.6 | INSUR (15/17,-) | 25.0 | 18.4 | sector_laggard |
| 2 | MJD | +26.9 | PROP (12/17,-) | 6.5 | -8.3 | sector_laggard |
| 3 | TFI | +25.0 | PKG (None/17,-) | 25.0 | 0.0 | sector_laggard |
| 4 | FNS | +22.2 | FIN (17/17,-) | -40.0 | -62.1 | dead_cat |
| 5 | SOLAR | +9.4 | CONS (1/17,T) | 45.8 | 59.1 | continuation |
| 6 | VNG | +6.4 | CONMAT (11/17,-) | -3.7 | 1.7 | dead_cat |
| 7 | BBL | +4.5 | BANK (5/17,T) | 7.2 | 12.7 | continuation |
| 8 | BTS | +3.6 | TRANS (16/17,-) | -19.2 | -32.4 | dead_cat |
| 9 | RCL | +3.0 | TRANS (16/17,-) | 29.5 | 51.1 | sector_laggard |
| 10 | AH | +2.9 | AUTO (None/17,-) | 13.4 | 30.9 | sector_laggard |
| 11 | RPC | +2.6 | ENERG (4/17,T) | 8.3 | 50.0 | continuation |
| 12 | MIDA | +2.5 | COMM (13/17,-) | 17.1 | 105.0 | sector_laggard |
| 13 | TU | +2.2 | FOOD (6/17,T) | 23.5 | 11.8 | continuation |
| 14 | UVAN | +2.1 | AGRI (8/17,-) | -15.4 | 1.2 | dead_cat |
| 15 | AI | +1.8 | ENERG (4/17,T) | 17.4 | 11.9 | continuation |
| 16 | KTB | +1.6 | BANK (5/17,T) | 22.8 | 54.0 | continuation |
| 17 | TRU | +1.6 | AUTO (None/17,-) | -1.6 | -0.5 | dead_cat |
| 18 | BAFS | +1.6 | ENERG (4/17,T) | -6.7 | 2.8 | dead_cat |
| 19 | TTB | +1.6 | BANK (5/17,T) | 8.3 | 32.0 | continuation |
| 20 | SAPPE | +1.6 | FOOD (6/17,T) | 9.0 | 3.0 | continuation |
| 21 | BLA | +1.5 | INSUR (15/17,-) | -13.1 | 8.0 | dead_cat |
| 22 | BTG | +1.4 | FOOD (6/17,T) | 6.4 | 22.6 | continuation |
| 23 | PRM | +1.4 | TRANS (16/17,-) | 1.6 | 38.7 | sector_laggard |
| 24 | PSL | +1.4 | TRANS (16/17,-) | 24.8 | 28.4 | sector_laggard |
| 25 | NEX | +1.4 | AUTO (None/17,-) | -27.5 | -31.5 | dead_cat |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | MONO | -18.2 | MEDIA (10/17,-) | -71.0 | -78.7 | breakdown |
| 2 | GJS | -11.1 | STEEL (None/17,-) | -38.5 | -27.3 | breakdown |
| 3 | SUPER | -8.3 | ENERG (4/17,T) | -8.3 | -0.0 | breakdown |
| 4 | ITD | -6.5 | CONS (1/17,T) | -21.6 | 7.4 | breakdown |
| 5 | SINGER | -5.6 | COMM (13/17,-) | 13.3 | 100.0 | pullback |
| 6 | NRF | -5.3 | FOOD (6/17,T) | -21.7 | -56.1 | breakdown |
| 7 | ESTAR | -4.3 | PROP (12/17,-) | 4.8 | 15.8 | pullback |
| 8 | TOP | -4.2 | ENERG (4/17,T) | 13.9 | 41.4 | pullback |
| 9 | TRC | -4.2 | CONS (1/17,T) | -61.7 | -54.0 | breakdown |
| 10 | FORTH | -3.8 | ICT (9/17,-) | -33.9 | 53.4 | breakdown |
| 11 | IVL | -3.6 | PETRO (3/17,T) | 2.7 | 47.1 | pullback |
| 12 | JMART | -3.5 | ICT (9/17,-) | -3.6 | 25.1 | breakdown |
| 13 | BYD | -3.5 | FIN (17/17,-) | -42.9 | -46.2 | breakdown |
| 14 | TKN | -3.2 | FOOD (6/17,T) | 30.1 | 28.8 | pullback |
| 15 | GPSC | -3.1 | ENERG (4/17,T) | 12.0 | 38.2 | pullback |
| 16 | BGRIM | -3.0 | ENERG (4/17,T) | 11.5 | 36.6 | pullback |
| 17 | PLANB | -3.0 | MEDIA (10/17,-) | 64.8 | 76.1 | pullback |
| 18 | ONEE | -2.8 | MEDIA (10/17,-) | -0.7 | 30.6 | breakdown |
| 19 | RBF | -2.7 | FOOD (6/17,T) | 4.1 | 53.0 | pullback |
| 20 | SCGP | -2.7 | PKG (None/17,-) | -6.3 | 50.6 | breakdown |
| 21 | JTS | -2.5 | ICT (9/17,-) | -75.1 | -71.5 | breakdown |
| 22 | SCN | -2.5 | ENERG (4/17,T) | -9.3 | -7.1 | breakdown |
| 23 | BCP | -2.5 | ENERG (4/17,T) | 18.8 | 43.9 | pullback |
| 24 | PLAT | -2.5 | PROP (12/17,-) | 35.9 | 40.7 | pullback |
| 25 | KK | -2.3 | UNKNOWN (None/17,-) | -16.8 | -9.7 | breakdown |

## Phenotype mix (top gainers)

continuation=9 dead_cat=8 sector_laggard=8 unknown=0 (classified=25)

## Anomaly evaluation

**TRIGGERED:**
- `sector-trans` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainers in sector TRANS across 3 runs since 2026-12-16
- `sector-bank` (sector-momfit-cluster): 8 momentum-fit (mom6>0) gainers in sector BANK across 3 runs since 2026-12-16
- `sector-food` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainers in sector FOOD across 3 runs since 2026-12-16
- `sector-energ` (sector-momfit-cluster): 6 momentum-fit (mom6>0) gainers in sector ENERG across 2 runs since 2026-12-16
- `sector-insur` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector INSUR across 3 runs since 2026-12-16
- `sector-prop` (sector-momfit-cluster): 3 momentum-fit (mom6>0) gainers in sector PROP across 2 runs since 2026-12-16

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 98.0 | top |
| 2 | ETRON | 81.1 | top |
| 3 | PETRO | 64.9 | top |
| 4 | ENERG | 48.6 | top |
| 5 | BANK | 33.7 | top |
| 6 | FOOD | 31.7 | top |
| 7 | TOURISM | 26.4 | - |
| 8 | AGRI | 24.9 | - |
| 9 | ICT | 22.6 | - |
| 10 | MEDIA | 21.0 | - |
| 11 | CONMAT | 17.7 | - |
| 12 | PROP | 17.4 | - |
| 13 | COMM | 15.6 | - |
| 14 | HELTH | 8.4 | - |
| 15 | INSUR | 6.6 | - |
| 16 | TRANS | -0.1 | - |
| 17 | FIN | -5.7 | - |

## References

- XAUUSD: 3614.5 (2026-12-23) d1 +0.20% mom6m -11.761829642844113
- MAI: 205.53 (2026-12-22) d1 -0.24% mom6m -5.76 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.040001 (2026-12-22) d1 -0.32% mom6m 1.43 [data/usd_thb.csv]
