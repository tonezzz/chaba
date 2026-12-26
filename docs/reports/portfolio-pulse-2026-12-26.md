# Portfolio pulse — 2026-12-26
generated 2026-12-26T07:17:35.215103+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,724/BG ≈ ฿58,435/BG → ~฿2,980,185; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (settrade-aihub-streaming, sync 0d old): 3 positions ≈ ฿156,357 — SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
  2039790 (Cash Balance): BANPU 12,199@12.00=฿146,388, BLISS 71,018@0.14=฿9,943, WIN 100@0.26=฿26
- **Total est**: ฿4,164,226 — gold@spot + funds@NAV + cash + SET@mkt-marks (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $102,192 vs $100,000 bench (2026-12-20); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 14 of 20 forward-tracked variants ahead of their benchmark; oldest forward window = 46d; 3 still insufficient data (2026-12-20)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-25T09:02:00): แท่ง รับ ฿58,300 / ขาย ฿58,500 · รูปพรรณ รับ ฿57,138 / ขาย ฿59,300 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-24 | 0.23 | 0.26 | 0.24 | 0.23 | 0 |
| THB abs2 | 2026-12-24 | 0.64 | 0.29 | 0.36 | 0.29 | 0 |

- **SET screen** (2026-12-25): idx_above=False, buy-zone 9 names: AWC, BANPU, BDMS, CBG, CRC, EGCO, GPSC, HMPRO, OSP
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-24 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.02 | BUY_ZONE | +11.5% | 2.93/2.84/2.75 | 3.11/3.20/3.29 |
| BANPU BZ | 12.10 | BUY_ZONE | +24.0% | 11.74/11.37/11.01 | 12.46/12.83/13.19 |
| BDMS BZ | 20.25 | BUY_ZONE | +4.5% | 19.64/19.04/18.43 | 20.86/21.46/22.07 |
| CBG BZ | 65.50 | BUY_ZONE | +35.7% | 63.53/61.57/59.61 | 67.47/69.43/71.40 |
| CRC BZ | 30.00 | BUY_ZONE | +18.7% | 29.10/28.20/27.30 | 30.90/31.80/32.70 |
| EGCO BZ | 130.50 | BUY_ZONE | +5.3% | 126.58/122.67/118.76 | 134.41/138.33/142.25 |
| GPSC BZ | 48.50 | BUY_ZONE | +7.6% | 47.05/45.59/44.13 | 49.95/51.41/52.87 |
| HMPRO BZ | 6.38 | BUY_ZONE | +0.7% | 6.19/6.00/5.81 | 6.57/6.76/6.95 |
| OSP BZ | 20.35 | BUY_ZONE | +21.1% | 19.74/19.13/18.52 | 20.96/21.57/22.18 |
| AEONTS VI | 89.00 | BELOW | -6.2% | 86.33/83.66/80.99 | 91.67/94.34/97.01 |
| BBL VI | 187.50 | ABOVE | +4.2% | 181.88/176.25/170.62 | 193.12/198.75/204.38 |
| RCL VI | 40.70 | ABOVE | +10.4% | 39.48/38.26/37.04 | 41.92/43.14/44.36 |
| SIRI VI | 1.44 | BELOW | -0.2% | 1.40/1.35/1.31 | 1.48/1.53/1.57 |
| SPALI VI | 15.25 | BELOW | -4.5% | 14.79/14.33/13.88 | 15.71/16.16/16.62 |
| TOP VI | 52.50 | BELOW | -5.9% | 50.92/49.35/47.77 | 54.08/55.65/57.23 |

### Advisors — forecast benchmark (2026-12-25T01:11)
278 predictions / 473 resolutions on file
- **dr80-buy-zone-ladder**: 12 open · no resolved yet
- **gold-bias-ladder-trend**: 18 open · 10d:n1/0% 12h:n13/31% 1d:n21/10% 3d:n17/12% 5d:n12/17%
- **gold-jump-hazard-regime**: 22 open · 1d:n18/33% 3d:n14/21% 5d:n10/10%
- **gold-jump-hazard-regime-beargate**: 22 open · 1d:n18/17% 3d:n14/21% 5d:n10/10%
- **gold-jump-hazard-regime-bearveto**: 22 open · 1d:n18/17% 3d:n14/21% 5d:n10/10%
- **gold-jump-hazard-regime-extgate**: 16 open · 1d:n12/58% 3d:n8/12% 5d:n4/0%
- **gold-jump-hazard-regime-extgate-bearveto**: 16 open · 1d:n12/25% 3d:n8/12% 5d:n4/0%
- **gold-jump-hazard-regime-extgate-gdxgate**: 16 open · 1d:n12/25% 3d:n8/12% 5d:n4/0%
- **gold-jump-hazard-regime-flat**: 22 open · 1d:n18/33% 3d:n14/21% 5d:n10/10%
- **gold-jump-hazard-regime-thb**: 11 open · 1d:n9/22% 3d:n7/14% 5d:n5/20%
- **gold-jump-hazard-regime-wide**: 22 open · 1d:n18/33% 3d:n14/21% 5d:n10/10%
- **gold-paper-check**: 1 open · 1d:n1/0% 3d:n1/0% 5d:n1/0%
- **gold-paper-oos**: 11 open · 10d:n2/0% 1d:n10/10% 3d:n8/12% 5d:n6/17%
- **gold-paper-oos-sm2t15mh730**: 10 open · 10d:n1/0% 1d:n9/11% 3d:n7/14% 5d:n5/20%
- **gold-paper-oos-vol**: 11 open · 10d:n2/0% 1d:n10/10% 3d:n8/12% 5d:n6/17%
- **set-buy-zone-ladder**: 39 open · 5d:n29/52%
- trail overlay THB: trail3_cool LONG/long Δ-0.15 | trail3_hot LONG/long Δ-0.28 | trail3_perst LONG/long Δ+0.05
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 36 long · top KBANK +90.2%, KTB +36.3%, AWC +36.0%
- set-trail ZT8_stop: 31 long · top BJC +28.8%, TISCO +28.2%, OSP +23.3%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
- **cash**: balances as-of per account; stale flagged >120d
