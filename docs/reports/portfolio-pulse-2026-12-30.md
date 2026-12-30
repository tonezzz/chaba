# Portfolio pulse — 2026-12-30
generated 2026-12-30T07:18:55.515424+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 61 BG held (25 lots, avg $2,048/BG) — mark $1,681/BG ≈ ฿57,096/BG → ~฿3,482,856; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (4 stale >120d)
- **SET equity** (settrade-aihub-streaming, sync 0d old): 3 positions ≈ ฿157,577 — SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
  2039790 (Cash Balance): BANPU 12,199@12.10=฿147,608, BLISS 71,018@0.14=฿9,943, WIN 100@0.27=฿27
- **Total est**: ฿4,668,118 — gold@spot + funds@NAV + cash + SET@mkt-marks (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $104,121 vs $100,000 bench (2026-12-27); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 17 of 27 forward-tracked variants ahead of their benchmark; oldest forward window = 52d; 1 still insufficient data (2026-12-27)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-29T16:58:00): แท่ง รับ ฿57,850 / ขาย ฿58,050 · รูปพรรณ รับ ฿56,698 / ขาย ฿58,850 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-29 | 0.01 | 0.01 | 0.01 | 0.02 | 0 |
| THB abs2 | 2026-12-29 | 0.65 | 0.03 | 0.23 | 0.08 | 0 |

- **SET screen** (2026-12-29): idx_above=False, buy-zone 11 names: AWC, BANPU, BH, BJC, CBG, COM7, CRC, EGCO, GPSC, MINT, OSP
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-28 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 2.96 | BUY_ZONE | +9.1% | 2.87/2.78/2.69 | 3.05/3.14/3.23 |
| BANPU BZ | 12.00 | BUY_ZONE | +22.2% | 11.64/11.28/10.92 | 12.36/12.72/13.08 |
| BH BZ | 185.50 | BUY_ZONE | +0.2% | 179.94/174.37/168.81 | 191.06/196.63/202.20 |
| BJC BZ | 21.15 | BUY_ZONE | +28.1% | 20.52/19.88/19.25 | 21.78/22.42/23.05 |
| CBG BZ | 65.25 | BUY_ZONE | +34.6% | 63.29/61.33/59.38 | 67.21/69.17/71.12 |
| COM7 BZ | 30.40 | BUY_ZONE | +8.6% | 29.49/28.58/27.66 | 31.31/32.22/33.14 |
| CRC BZ | 29.80 | BUY_ZONE | +17.5% | 28.91/28.01/27.12 | 30.69/31.59/32.48 |
| EGCO BZ | 131.50 | BUY_ZONE | +6.0% | 127.55/123.61/119.67 | 135.44/139.39/143.34 |
| GPSC BZ | 47.50 | BUY_ZONE | +5.3% | 46.07/44.65/43.23 | 48.93/50.35/51.78 |
| MINT BZ | 23.20 | BUY_ZONE | +4.0% | 22.50/21.81/21.11 | 23.90/24.59/25.29 |
| OSP BZ | 19.85 | BUY_ZONE | +18.0% | 19.25/18.66/18.06 | 20.45/21.04/21.64 |
| AEONTS VI | 89.00 | BELOW | -6.2% | 86.33/83.66/80.99 | 91.67/94.34/97.01 |
| BBL VI | 189.00 | ABOVE | +4.9% | 183.33/177.66/171.99 | 194.67/200.34/206.01 |
| RCL VI | 40.80 | ABOVE | +10.3% | 39.58/38.35/37.13 | 42.02/43.25/44.47 |
| SIRI VI | 1.43 | BELOW | -0.8% | 1.39/1.34/1.30 | 1.47/1.52/1.56 |
| SPALI VI | 15.35 | BELOW | -3.6% | 14.89/14.43/13.97 | 15.81/16.27/16.73 |
| TOP VI | 53.25 | BELOW | -4.6% | 51.65/50.05/48.46 | 54.85/56.45/58.04 |

### Advisors — forecast benchmark (2026-12-29T01:11)
375 predictions / 840 resolutions on file
- **dr80-buy-zone-ladder**: 20 open · no resolved yet
- **gold-bias-ladder-trend**: 17 open · 10d:n5/0% 12h:n16/31% 1d:n27/22% 3d:n25/24% 5d:n21/10%
- **gold-jump-hazard-regime**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/36% 5d:n18/22%
- **gold-jump-hazard-regime-beargate**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/23% 5d:n18/17%
- **gold-jump-hazard-regime-bearveto**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/23% 5d:n18/17%
- **gold-jump-hazard-regime-extgate**: 24 open · 10d:n2/0% 1d:n20/50% 3d:n16/38% 5d:n12/25%
- **gold-jump-hazard-regime-extgate-bearveto**: 24 open · 10d:n2/0% 1d:n20/45% 3d:n16/19% 5d:n12/17%
- **gold-jump-hazard-regime-extgate-gdxgate**: 24 open · 10d:n2/0% 1d:n20/40% 3d:n16/12% 5d:n12/17%
- **gold-jump-hazard-regime-flat**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/36% 5d:n18/22%
- **gold-jump-hazard-regime-thb**: 15 open · 10d:n4/0% 1d:n13/38% 3d:n11/36% 5d:n9/22%
- **gold-jump-hazard-regime-wide**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/36% 5d:n18/22%
- **gold-paper-check**: 1 open · 1d:n1/0% 3d:n1/0% 5d:n1/0%
- **gold-paper-oos**: 13 open · 10d:n6/0% 1d:n12/17% 3d:n11/18% 5d:n10/10%
- **gold-paper-oos-sm2t15mh730**: 12 open · 10d:n5/0% 1d:n11/18% 3d:n10/20% 5d:n9/11%
- **gold-paper-oos-vol**: 13 open · 10d:n6/0% 1d:n12/17% 3d:n11/18% 5d:n10/10%
- **set-buy-zone-ladder**: 50 open · 10d:n28/57% 5d:n34/50%
- trail overlay THB: trail3_cool LONG/long Δ-0.14 | trail3_hot LONG/long Δ-0.27 | trail3_perst LONG/long Δ+0.06
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +88.6%, KTB +34.5%, AWC +33.3%
- set-trail ZT8_stop: 30 long · top TISCO +28.7%, BJC +28.2%, TU +14.2%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
- **cash**: balances as-of per account; stale flagged >120d
