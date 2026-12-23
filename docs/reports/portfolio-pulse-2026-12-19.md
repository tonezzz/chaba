# Portfolio pulse — 2026-12-19
generated 2026-12-19T07:19:16.399601+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,738/BG ≈ ฿59,421/BG → ~฿3,030,471; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (2026-08 settlement-synced, sync 0d old): 3 positions ≈ ฿159,408 — statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
  merged (all): BANPU 12,199@12.25=฿149,438, BLISS 71,018@0.14=฿9,943, WIN 100@0.28=฿28
- **Total est**: ฿4,058,156 — gold@spot + funds@NAV + cash + SET@cost-basis (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $100,000 vs $100,000 bench (2026-12-14); 14 names EW
  last picks: CMCSA(82.3), QCOM(80.0), INTU(79.8), NKE(77.7), ACN(77.0), ADBE(74.2), CRM(73.3), MRK(72.5)
- Scoreboard: 1 of 11 forward-tracked variants ahead of their benchmark; oldest forward window = 42d (2026-12-15)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-18T16:55:00): แท่ง รับ ฿58,950 / ขาย ฿59,150 · รูปพรรณ รับ ฿57,775 / ขาย ฿59,950 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-18 | 1.00 | 0.53 | 0.84 | 0.56 | 0 |
| THB abs2 | 2026-12-18 | 0.69 | 0.47 | 0.50 | 0.52 | 0 |

- **SET screen** (2026-12-18): idx_above=False, buy-zone 22 names: AWC, BANPU, BDMS, BEM, BH, BJC, COM7, CPALL, CRC, EGCO, GPSC, KBANK, KKP, KTB, KTC
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-17 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.06 | BUY_ZONE | +13.4% | 2.97/2.88/2.78 | 3.15/3.24/3.34 |
| BANPU BZ | 12.25 | BUY_ZONE | +27.8% | 11.88/11.51/11.15 | 12.62/12.99/13.35 |
| BDMS BZ | 20.55 | BUY_ZONE | +5.8% | 19.93/19.32/18.70 | 21.17/21.78/22.40 |
| BEM BZ | 6.72 | BUY_ZONE | +10.2% | 6.52/6.32/6.12 | 6.92/7.12/7.32 |
| BH BZ | 186.50 | BUY_ZONE | +0.6% | 180.91/175.31/169.72 | 192.09/197.69/203.29 |
| BJC BZ | 20.90 | BUY_ZONE | +28.0% | 20.27/19.65/19.02 | 21.53/22.15/22.78 |
| COM7 BZ | 30.50 | BUY_ZONE | +9.7% | 29.59/28.67/27.76 | 31.41/32.33/33.25 |
| CPALL BZ | 50.75 | BUY_ZONE | +8.8% | 49.23/47.70/46.18 | 52.27/53.80/55.32 |
| CRC BZ | 30.10 | BUY_ZONE | +20.0% | 29.20/28.29/27.39 | 31.00/31.91/32.81 |
| EGCO BZ | 132.50 | BUY_ZONE | +7.1% | 128.53/124.55/120.58 | 136.47/140.45/144.43 |
| GPSC BZ | 49.30 | BUY_ZONE | +9.7% | 47.82/46.34/44.86 | 50.78/52.26/53.74 |
| KBANK BZ | 243.00 | BUY_ZONE | +8.8% | 235.71/228.42/221.13 | 250.29/257.58/264.87 |
| KKP BZ | 104.00 | BUY_ZONE | +5.3% | 100.88/97.76/94.64 | 107.12/110.24/113.36 |
| KTB BZ | 42.30 | BUY_ZONE | +7.9% | 41.03/39.76/38.49 | 43.57/44.84/46.11 |
| KTC BZ | 35.20 | BUY_ZONE | +4.2% | 34.14/33.09/32.03 | 36.26/37.31/38.37 |
| OSP BZ | 20.90 | BUY_ZONE | +24.7% | 20.27/19.65/19.02 | 21.53/22.15/22.78 |
| RATCH BZ | 34.10 | BUY_ZONE | +0.2% | 33.08/32.05/31.03 | 35.12/36.15/37.17 |
| RCL BZ | 37.90 | BUY_ZONE | +3.5% | 36.76/35.63/34.49 | 39.04/40.17/41.31 |
| SCB BZ | 150.50 | BUY_ZONE | +2.3% | 145.98/141.47/136.96 | 155.02/159.53/164.05 |
| TCAP BZ | 77.75 | BUY_ZONE | +10.3% | 75.42/73.08/70.75 | 80.08/82.42/84.75 |
| TISCO BZ | 124.00 | BUY_ZONE | +2.8% | 120.28/116.56/112.84 | 127.72/131.44/135.16 |
| TU BZ | 13.70 | BUY_ZONE | +12.2% | 13.29/12.88/12.47 | 14.11/14.52/14.93 |
| AEONTS VI | 88.75 | BELOW | -6.8% | 86.09/83.42/80.76 | 91.41/94.08/96.74 |
| BBL VI | 177.50 | BELOW | -1.2% | 172.17/166.85/161.53 | 182.83/188.15/193.48 |
| RCL VI | 37.90 | BUY_ZONE | +3.5% | 36.76/35.63/34.49 | 39.04/40.17/41.31 |
| SIRI VI | 1.42 | BELOW | -1.8% | 1.38/1.33/1.29 | 1.46/1.51/1.55 |
| SPALI VI | 15.15 | BELOW | -5.6% | 14.70/14.24/13.79 | 15.60/16.06/16.51 |
| TOP VI | 53.00 | BELOW | -5.0% | 51.41/49.82/48.23 | 54.59/56.18/57.77 |

### Advisors — forecast benchmark (2026-12-18T13:44)
111 predictions / 55 resolutions on file
- **gold-bias-ladder-trend**: 10 open · 12h:n5/20% 1d:n8/0% 3d:n4/0%
- **gold-jump-hazard-regime**: 8 open · 1d:n4/0%
- **gold-jump-hazard-regime-beargate**: 8 open · 1d:n4/0%
- **gold-jump-hazard-regime-bearveto**: 8 open · 1d:n4/0%
- **gold-jump-hazard-regime-flat**: 8 open · 1d:n4/0%
- **gold-jump-hazard-regime-thb**: 4 open · 1d:n2/0%
- **gold-jump-hazard-regime-wide**: 8 open · 1d:n4/0%
- **gold-paper-oos**: 5 open · 1d:n4/0% 3d:n2/0%
- **gold-paper-oos-sm2t15mh730**: 4 open · 1d:n3/0% 3d:n1/0%
- **gold-paper-oos-vol**: 5 open · 1d:n4/0% 3d:n2/0%
- trail overlay THB: trail3_cool LONG/long Δ-0.16 | trail3_hot LONG/long Δ-0.30 | trail3_perst LONG/long Δ+0.05
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +84.1%, COM7 +33.2%, KTB +30.1%
- set-trail ZT8_stop: 29 long · top CBG +33.3%, TISCO +27.2%, BJC +26.7%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
- **cash**: balances as-of per account; stale flagged >120d
