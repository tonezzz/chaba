# SET anomaly scan — 2026-12-21

Script: `experiments/gold-thb-usd-causality/live/set_anomaly_scan.py` — card `recurring-set-gainer-loser-anomaly-scan-823be4`. JSON: `docs/reports/set-anomaly-scan-2026-12-21.json`.

## Market context

- regime6m gate (SET mom6): **FLAT** (mom6 -8.8%, mom12 13.7%)
- MAI+USDTHB dual-momentum long: **False** (MAI mom6m -4.91%, USDTHB mom6m 2.18%)
- day stats: 126 up / 96 down / 7 flat, median +0.00%, mean +0.44% (59 fetch failures)

## Top gainers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | phenotype |
|---|---|---|---|---|---|---|
| 1 | THRE | +31.4 | INSUR (15/17,-) | 31.4 | 21.1 | sector_laggard |
| 2 | SUPER | +9.1 | ENERG (4/17,T) | -0.0 | 20.0 | dead_cat |
| 3 | BYD | +7.4 | FIN (17/17,-) | -39.6 | -45.3 | dead_cat |
| 4 | BWG | +5.9 | PROF (None/17,-) | -37.9 | -35.7 | dead_cat |
| 5 | NRF | +5.6 | FOOD (6/17,T) | -17.4 | -53.7 | dead_cat |
| 6 | DELTA | +4.0 | ETRON (2/17,T) | -50.0 | -12.8 | dead_cat |
| 7 | RBF | +4.0 | FOOD (6/17,T) | 12.2 | 52.7 | continuation |
| 8 | MJD | +4.0 | PROP (11/17,-) | -13.3 | -29.7 | dead_cat |
| 9 | SMT | +3.6 | ETRON (2/17,T) | 57.8 | 389.7 | continuation |
| 10 | SJWD | +3.6 | TRANS (16/17,-) | 50.0 | 57.2 | sector_laggard |
| 11 | KK | +3.6 | UNKNOWN (None/17,-) | -15.7 | -11.3 | dead_cat |
| 12 | KCE | +3.5 | ETRON (2/17,T) | 61.9 | 171.7 | continuation |
| 13 | ITD | +3.3 | CONS (1/17,T) | -11.4 | 19.2 | dead_cat |
| 14 | MONO | +3.1 | MEDIA (9/17,-) | -63.3 | -74.0 | dead_cat |
| 15 | RPC | +2.7 | ENERG (4/17,T) | 8.6 | 40.7 | continuation |
| 16 | RCL | +2.6 | TRANS (16/17,-) | 23.7 | 48.0 | sector_laggard |
| 17 | TCAP | +2.5 | BANK (5/17,T) | 32.0 | 41.2 | continuation |
| 18 | SINGER | +2.4 | COMM (13/17,-) | 14.9 | 105.7 | sector_laggard |
| 19 | PSL | +2.1 | TRANS (16/17,-) | 24.0 | 32.4 | sector_laggard |
| 20 | BGRIM | +2.0 | ENERG (4/17,T) | 22.0 | 41.8 | continuation |
| 21 | IRPC | +2.0 | ENERG (4/17,T) | 19.5 | 108.0 | continuation |
| 22 | KKP | +1.9 | BANK (5/17,T) | 20.6 | 65.9 | continuation |
| 23 | ADVANC | +1.8 | ICT (10/17,-) | -6.7 | 7.3 | dead_cat |
| 24 | AAV | +1.8 | TRANS (16/17,-) | -49.6 | -49.1 | dead_cat |
| 25 | BANPU | +1.7 | ENERG (4/17,T) | 127.1 | 157.4 | continuation |

## Top losers

| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | kind |
|---|---|---|---|---|---|---|
| 1 | TRC | -4.0 | CONS (1/17,T) | -60.0 | -41.5 | breakdown |
| 2 | KSL | -3.9 | FOOD (6/17,T) | -8.6 | 12.9 | breakdown |
| 3 | RATCH | -3.6 | ENERG (4/17,T) | 11.9 | 14.7 | pullback |
| 4 | FNS | -3.6 | FIN (17/17,-) | -46.0 | -67.9 | breakdown |
| 5 | ANAN | -3.2 | PROP (11/17,-) | -6.2 | -30.2 | breakdown |
| 6 | SOLAR | -3.0 | CONS (1/17,T) | 23.1 | 60.0 | pullback |
| 7 | BTG | -2.7 | FOOD (6/17,T) | 5.4 | 22.3 | pullback |
| 8 | BLAND | -2.1 | PROP (11/17,-) | 2.2 | 4.5 | pullback |
| 9 | TRU | -2.1 | AUTO (None/17,-) | -3.1 | -2.1 | breakdown |
| 10 | AURA | -2.0 | FASHION (None/17,-) | -10.9 | -12.8 | breakdown |
| 11 | DOHOME | -1.8 | COMM (13/17,-) | -5.3 | -15.3 | breakdown |
| 12 | TTW | -1.8 | ENERG (4/17,T) | 5.5 | 10.8 | pullback |
| 13 | BTS | -1.8 | TRANS (16/17,-) | -18.9 | -36.7 | breakdown |
| 14 | GBX | -1.8 | FIN (17/17,-) | -1.8 | 3.7 | breakdown |
| 15 | SPRC | -1.6 | ENERG (4/17,T) | 79.3 | 110.9 | pullback |
| 16 | MOSHI | -1.5 | COMM (13/17,-) | -9.9 | -2.6 | breakdown |
| 17 | BJCHI | -1.4 | CONS (1/17,T) | 240.0 | 361.0 | pullback |
| 18 | ORI | -1.4 | PROP (11/17,-) | -17.0 | -32.2 | breakdown |
| 19 | AOT | -1.4 | TRANS (16/17,-) | -10.2 | 19.1 | breakdown |
| 20 | GUNKUL | -1.4 | ENERG (4/17,T) | 10.6 | 139.3 | pullback |
| 21 | SCC | -1.3 | CONMAT (12/17,-) | -2.9 | 22.8 | breakdown |
| 22 | MBK | -1.2 | PROP (11/17,-) | 7.2 | 15.9 | pullback |
| 23 | CHG | -1.2 | HELTH (14/17,-) | 14.5 | 7.8 | pullback |
| 24 | PTG | -1.1 | ENERG (4/17,T) | -8.3 | -3.9 | breakdown |
| 25 | STA | -1.1 | AGRI (8/17,-) | -1.6 | 52.5 | breakdown |

## Phenotype mix (top gainers)

continuation=9 dead_cat=11 sector_laggard=5 unknown=0 (classified=25)

## Anomaly evaluation

No repeat-pattern trigger — single-day noise stays here.

## Sector mom12 ranking

| rank | sector | mom12% | tercile |
|---|---|---|---|
| 1 | CONS | 94.3 | top |
| 2 | ETRON | 79.2 | top |
| 3 | PETRO | 70.2 | top |
| 4 | ENERG | 50.5 | top |
| 5 | BANK | 34.2 | top |
| 6 | FOOD | 29.8 | top |
| 7 | TOURISM | 27.1 | - |
| 8 | AGRI | 24.2 | - |
| 9 | MEDIA | 24.1 | - |
| 10 | ICT | 20.7 | - |
| 11 | PROP | 19.1 | - |
| 12 | CONMAT | 16.6 | - |
| 13 | COMM | 15.9 | - |
| 14 | HELTH | 8.9 | - |
| 15 | INSUR | 4.5 | - |
| 16 | TRANS | -0.4 | - |
| 17 | FIN | -6.0 | - |

## References

- XAUUSD: 3661.199951171875 (2026-12-21) d1 -0.45% mom6m -8.670926297705028
- MAI: 204.91 (2026-12-18) d1 +0.20% mom6m -4.91 [data/mai.csv (siamchart EOD)]
- USDTHB: 34.220001 (2026-12-20) d1 +0.09% mom6m 2.18 [data/usd_thb.csv]
