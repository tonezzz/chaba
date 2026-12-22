# Portfolio pulse — 2026-12-22
generated 2026-12-22T07:19:59.585178+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,724/BG ≈ ฿58,870/BG → ~฿3,002,370; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (2026-08 settlement-synced, sync 0d old): 3 positions ≈ ฿155,749 — statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
  merged (all): BANPU 12,199@11.95=฿145,778, BLISS 71,018@0.14=฿9,943, WIN 100@0.28=฿28
- **Total est**: ฿4,030,055 — gold@spot + funds@NAV + cash + SET@cost-basis (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $102,192 vs $100,000 bench (2026-12-20); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 14 of 20 forward-tracked variants ahead of their benchmark; oldest forward window = 46d; 3 still insufficient data (2026-12-20)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-21T17:17:00): แท่ง รับ ฿58,900 / ขาย ฿59,100 · รูปพรรณ รับ ฿57,729 / ขาย ฿59,900 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-21 | 0.43 | 0.44 | 0.43 | 0.44 | 0 |
| THB abs2 | 2026-12-21 | 0.79 | 0.36 | 0.46 | 0.46 | 0 |

- **SET screen** (2026-12-21): idx_above=False, buy-zone 19 names: AWC, BANPU, BDMS, BEM, BJC, CBG, CPALL, CRC, EGCO, KBANK, KKP, KTB, KTC, OSP, RATCH
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-18 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.06 | BUY_ZONE | +13.3% | 2.97/2.88/2.78 | 3.15/3.24/3.34 |
| BANPU BZ | 11.95 | BUY_ZONE | +24.2% | 11.59/11.23/10.87 | 12.31/12.67/13.03 |
| BDMS BZ | 20.55 | BUY_ZONE | +5.9% | 19.93/19.32/18.70 | 21.17/21.78/22.40 |
| BEM BZ | 6.72 | BUY_ZONE | +10.1% | 6.52/6.32/6.12 | 6.92/7.12/7.32 |
| BJC BZ | 21.25 | BUY_ZONE | +29.9% | 20.61/19.97/19.34 | 21.89/22.53/23.16 |
| CBG BZ | 65.00 | BUY_ZONE | +35.7% | 63.05/61.10/59.15 | 66.95/68.90/70.85 |
| CPALL BZ | 50.50 | BUY_ZONE | +8.3% | 48.98/47.47/45.95 | 52.02/53.53/55.05 |
| CRC BZ | 29.90 | BUY_ZONE | +19.0% | 29.00/28.11/27.21 | 30.80/31.69/32.59 |
| EGCO BZ | 131.00 | BUY_ZONE | +5.8% | 127.07/123.14/119.21 | 134.93/138.86/142.79 |
| KBANK BZ | 243.00 | BUY_ZONE | +8.7% | 235.71/228.42/221.13 | 250.29/257.58/264.87 |
| KKP BZ | 105.00 | BUY_ZONE | +6.1% | 101.85/98.70/95.55 | 108.15/111.30/114.45 |
| KTB BZ | 42.50 | BUY_ZONE | +8.3% | 41.23/39.95/38.68 | 43.77/45.05/46.33 |
| KTC BZ | 35.30 | BUY_ZONE | +4.5% | 34.24/33.18/32.12 | 36.36/37.42/38.48 |
| OSP BZ | 20.75 | BUY_ZONE | +23.7% | 20.13/19.50/18.88 | 21.37/22.00/22.62 |
| RATCH BZ | 35.70 | BUY_ZONE | +4.8% | 34.63/33.56/32.49 | 36.77/37.84/38.91 |
| RCL BZ | 38.60 | BUY_ZONE | +5.3% | 37.44/36.28/35.13 | 39.76/40.92/42.07 |
| SCB BZ | 151.00 | BUY_ZONE | +2.6% | 146.47/141.94/137.41 | 155.53/160.06/164.59 |
| TISCO BZ | 124.00 | BUY_ZONE | +2.7% | 120.28/116.56/112.84 | 127.72/131.44/135.16 |
| TU BZ | 14.00 | BUY_ZONE | +14.6% | 13.58/13.16/12.74 | 14.42/14.84/15.26 |
| AEONTS VI | 88.75 | BELOW | -6.7% | 86.09/83.42/80.76 | 91.41/94.08/96.74 |
| BBL VI | 177.50 | BELOW | -1.2% | 172.17/166.85/161.53 | 182.83/188.15/193.48 |
| RCL VI | 38.60 | BUY_ZONE | +5.3% | 37.44/36.28/35.13 | 39.76/40.92/42.07 |
| SIRI VI | 1.43 | BELOW | -1.0% | 1.39/1.34/1.30 | 1.47/1.52/1.56 |
| SPALI VI | 15.25 | BELOW | -4.9% | 14.79/14.33/13.88 | 15.71/16.16/16.62 |
| TOP VI | 53.75 | BELOW | -3.7% | 52.14/50.52/48.91 | 55.36/56.98/58.59 |

### Advisors — forecast benchmark (2026-12-21T01:15)
176 predictions / 186 resolutions on file
- **gold-bias-ladder-trend**: 10 open · 12h:n7/29% 1d:n12/0% 3d:n10/20% 5d:n6/33%
- **gold-jump-hazard-regime**: 14 open · 1d:n10/30% 3d:n6/33% 5d:n2/50%
- **gold-jump-hazard-regime-beargate**: 14 open · 1d:n10/20% 3d:n6/33% 5d:n2/50%
- **gold-jump-hazard-regime-bearveto**: 14 open · 1d:n10/20% 3d:n6/33% 5d:n2/50%
- **gold-jump-hazard-regime-extgate**: 8 open · 1d:n4/100%
- **gold-jump-hazard-regime-extgate-bearveto**: 8 open · 1d:n4/50%
- **gold-jump-hazard-regime-extgate-gdxgate**: 8 open · 1d:n4/50%
- **gold-jump-hazard-regime-flat**: 14 open · 1d:n10/30% 3d:n6/33% 5d:n2/50%
- **gold-jump-hazard-regime-thb**: 7 open · 1d:n5/20% 3d:n3/33% 5d:n1/100%
- **gold-jump-hazard-regime-wide**: 14 open · 1d:n10/30% 3d:n6/33% 5d:n2/50%
- **gold-paper-check**: 1 open · 1d:n1/0%
- **gold-paper-oos**: 7 open · 1d:n6/0% 3d:n5/20% 5d:n3/33%
- **gold-paper-oos-sm2t15mh730**: 6 open · 1d:n5/0% 3d:n4/25% 5d:n2/50%
- **gold-paper-oos-vol**: 7 open · 1d:n6/0% 3d:n5/20% 5d:n3/33%
- trail overlay THB: trail3_cool LONG/long Δ-0.15 | trail3_hot LONG/long Δ-0.28 | trail3_perst LONG/long Δ+0.06
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +84.1%, AWC +37.8%, COM7 +34.1%
- set-trail ZT8_stop: 29 long · top BJC +28.8%, TISCO +27.2%, OSP +25.8%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
- **cash**: balances as-of per account; stale flagged >120d
