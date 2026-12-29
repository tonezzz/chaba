# Portfolio pulse — 2026-12-29
generated 2026-12-29T07:17:37.981283+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 56 BG held (24 lots, avg $2,079/BG) — mark $1,710/BG ≈ ฿58,181/BG → ~฿3,258,136; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (settrade-aihub-streaming, sync 0d old): 3 positions ≈ ฿156,358 — SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
  2039790 (Cash Balance): BANPU 12,199@12.00=฿146,388, BLISS 71,018@0.14=฿9,943, WIN 100@0.27=฿27
- **Total est**: ฿4,442,178 — gold@spot + funds@NAV + cash + SET@mkt-marks (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $104,121 vs $100,000 bench (2026-12-27); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 17 of 27 forward-tracked variants ahead of their benchmark; oldest forward window = 52d; 1 still insufficient data (2026-12-27)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-28T16:42:00): แท่ง รับ ฿57,950 / ขาย ฿58,150 · รูปพรรณ รับ ฿56,789 / ขาย ฿58,950 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-28 | 0.13 | 0.15 | 0.14 | 0.15 | 0 |
| THB abs2 | 2026-12-28 | 0.48 | 0.23 | 0.27 | 0.24 | 0 |

- **SET screen** (2026-12-28): idx_above=False, buy-zone 10 names: AWC, BDMS, BJC, COM7, CRC, EGCO, GPSC, MINT, OSP, RATCH
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-25 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.00 | BUY_ZONE | +10.7% | 2.91/2.82/2.73 | 3.09/3.18/3.27 |
| BDMS BZ | 20.35 | BUY_ZONE | +5.0% | 19.74/19.13/18.52 | 20.96/21.57/22.18 |
| BJC BZ | 21.05 | BUY_ZONE | +27.7% | 20.42/19.79/19.16 | 21.68/22.31/22.94 |
| COM7 BZ | 30.70 | BUY_ZONE | +9.7% | 29.78/28.86/27.94 | 31.62/32.54/33.46 |
| CRC BZ | 29.70 | BUY_ZONE | +17.3% | 28.81/27.92/27.03 | 30.59/31.48/32.37 |
| EGCO BZ | 130.00 | BUY_ZONE | +4.9% | 126.10/122.20/118.30 | 133.90/137.80/141.70 |
| GPSC BZ | 47.80 | BUY_ZONE | +6.0% | 46.37/44.93/43.50 | 49.23/50.67/52.10 |
| MINT BZ | 23.25 | BUY_ZONE | +4.2% | 22.55/21.86/21.16 | 23.95/24.64/25.34 |
| OSP BZ | 20.05 | BUY_ZONE | +19.2% | 19.45/18.85/18.25 | 20.65/21.25/21.85 |
| RATCH BZ | 34.40 | BUY_ZONE | +0.8% | 33.37/32.34/31.30 | 35.43/36.46/37.50 |
| AEONTS VI | 89.00 | BELOW | -6.2% | 86.33/83.66/80.99 | 91.67/94.34/97.01 |
| BBL VI | 188.50 | ABOVE | +4.7% | 182.84/177.19/171.53 | 194.16/199.81/205.47 |
| RCL VI | 40.40 | ABOVE | +9.4% | 39.19/37.98/36.76 | 41.61/42.82/44.04 |
| SIRI VI | 1.44 | BELOW | -0.1% | 1.40/1.35/1.31 | 1.48/1.53/1.57 |
| SPALI VI | 15.25 | BELOW | -4.4% | 14.79/14.33/13.88 | 15.71/16.16/16.62 |
| TOP VI | 52.25 | BELOW | -6.4% | 50.68/49.11/47.55 | 53.82/55.39/56.95 |

### Advisors — forecast benchmark (2026-12-28T14:08)
343 predictions / 741 resolutions on file
- **dr80-buy-zone-ladder**: 13 open · no resolved yet
- **gold-bias-ladder-trend**: 16 open · 10d:n4/0% 12h:n15/33% 1d:n25/24% 3d:n25/24% 5d:n19/11%
- **gold-jump-hazard-regime**: 28 open · 10d:n6/0% 1d:n24/38% 3d:n20/40% 5d:n16/25%
- **gold-jump-hazard-regime-beargate**: 28 open · 10d:n6/0% 1d:n24/38% 3d:n20/25% 5d:n16/12%
- **gold-jump-hazard-regime-bearveto**: 28 open · 10d:n6/0% 1d:n24/38% 3d:n20/25% 5d:n16/12%
- **gold-jump-hazard-regime-extgate**: 22 open · 1d:n18/56% 3d:n14/43% 5d:n10/30%
- **gold-jump-hazard-regime-extgate-bearveto**: 22 open · 1d:n18/50% 3d:n14/21% 5d:n10/10%
- **gold-jump-hazard-regime-extgate-gdxgate**: 22 open · 1d:n18/44% 3d:n14/14% 5d:n10/10%
- **gold-jump-hazard-regime-flat**: 28 open · 10d:n6/0% 1d:n24/38% 3d:n20/40% 5d:n16/25%
- **gold-jump-hazard-regime-thb**: 14 open · 10d:n3/0% 1d:n12/42% 3d:n10/40% 5d:n8/25%
- **gold-jump-hazard-regime-wide**: 28 open · 10d:n6/0% 1d:n24/38% 3d:n20/40% 5d:n16/25%
- **gold-paper-check**: 1 open · 1d:n1/0% 3d:n1/0% 5d:n1/0%
- **gold-paper-oos**: 12 open · 10d:n5/0% 1d:n11/18% 3d:n11/18% 5d:n9/11%
- **gold-paper-oos-sm2t15mh730**: 11 open · 10d:n4/0% 1d:n10/20% 3d:n10/20% 5d:n8/12%
- **gold-paper-oos-vol**: 12 open · 10d:n5/0% 1d:n11/18% 3d:n11/18% 5d:n9/11%
- **set-buy-zone-ladder**: 47 open · 10d:n17/71% 5d:n29/52%
- trail overlay THB: trail3_cool LONG/long Δ-0.12 | trail3_hot LONG/long Δ-0.25 | trail3_perst LONG/long Δ+0.07
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +90.2%, KTB +35.4%, AWC +35.1%
- set-trail ZT8_stop: 30 long · top CBG +32.3%, TISCO +29.2%, OSP +21.5%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
- **cash**: balances as-of per account; stale flagged >120d
