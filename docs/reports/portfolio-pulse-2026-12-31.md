# Portfolio pulse — 2026-12-31
generated 2026-12-31T07:18:20.672310+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 61 BG held (25 lots, avg $2,048/BG) — mark $1,671/BG ≈ ฿56,796/BG → ~฿3,464,556; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (4 stale >120d)
- **SET equity** (settrade-aihub-streaming, sync 0d old): 8 positions ≈ ฿156,177 — SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
  2039790 (Cash Balance): AEONTS 100@88.25=฿8,825, BANPU 7,199@12.05=฿86,748, BBL 100@193.50=฿19,350, BLISS 71,018@0.14=฿9,943, RCL 300@42.70=฿12,810, SPALI 500@15.35=฿7,675, TOP 200@54.00=฿10,800, WIN 100@0.27=฿27
- **Total est**: ฿4,648,418 — gold@spot + funds@NAV + cash + SET@mkt-marks (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $104,121 vs $100,000 bench (2026-12-27); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 17 of 27 forward-tracked variants ahead of their benchmark; oldest forward window = 52d; 1 still insufficient data (2026-12-27)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-30T16:20:00): แท่ง รับ ฿57,050 / ขาย ฿57,250 · รูปพรรณ รับ ฿55,910 / ขาย ฿58,050 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-30 | 0.01 | 0.01 | 0.01 | 0.02 | 0 |
| THB abs2 | 2026-12-30 | 0.91 | 0.09 | 0.34 | 0.09 | 0 |

- **SET screen** (2026-12-29): idx_above=False, buy-zone 5 names: AWC, BANPU, CBG, GPSC, OSP
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-29 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.04 | BUY_ZONE | +11.9% | 2.95/2.86/2.77 | 3.13/3.22/3.31 |
| BANPU BZ | 12.10 | BUY_ZONE | +22.8% | 11.74/11.37/11.01 | 12.46/12.83/13.19 |
| CBG BZ | 66.25 | BUY_ZONE | +36.4% | 64.26/62.27/60.29 | 68.24/70.23/72.21 |
| GPSC BZ | 48.30 | BUY_ZONE | +7.0% | 46.85/45.40/43.95 | 49.75/51.20/52.65 |
| OSP BZ | 20.30 | BUY_ZONE | +20.6% | 19.69/19.08/18.47 | 20.91/21.52/22.13 |
| AEONTS VI | 88.50 | BELOW | -6.6% | 85.84/83.19/80.53 | 91.16/93.81/96.47 |
| BBL VI | 192.00 | ABOVE | +6.6% | 186.24/180.48/174.72 | 197.76/203.52/209.28 |
| RCL VI | 41.70 | ABOVE | +12.6% | 40.45/39.20/37.95 | 42.95/44.20/45.45 |
| SIRI VI | 1.45 | ABOVE | +0.6% | 1.41/1.36/1.32 | 1.49/1.54/1.58 |
| SPALI VI | 15.50 | BELOW | -2.6% | 15.04/14.57/14.11 | 15.96/16.43/16.89 |
| TOP VI | 53.50 | BELOW | -4.1% | 51.89/50.29/48.69 | 55.11/56.71/58.32 |

### Advisors — forecast benchmark (2026-12-30T01:11)
399 predictions / 927 resolutions on file
- **dr80-buy-zone-ladder**: 21 open · no resolved yet
- **gold-bias-ladder-trend**: 17 open · 10d:n5/0% 12h:n18/28% 1d:n29/21% 3d:n25/24% 5d:n25/8%
- **gold-jump-hazard-regime**: 32 open · 10d:n10/0% 1d:n28/32% 3d:n24/33% 5d:n20/20%
- **gold-jump-hazard-regime-beargate**: 32 open · 10d:n10/0% 1d:n28/32% 3d:n24/21% 5d:n20/15%
- **gold-jump-hazard-regime-bearveto**: 32 open · 10d:n10/0% 1d:n28/32% 3d:n24/21% 5d:n20/15%
- **gold-jump-hazard-regime-extgate**: 26 open · 10d:n4/0% 1d:n22/45% 3d:n18/33% 5d:n14/21%
- **gold-jump-hazard-regime-extgate-bearveto**: 26 open · 10d:n4/0% 1d:n22/41% 3d:n18/17% 5d:n14/14%
- **gold-jump-hazard-regime-extgate-gdxgate**: 26 open · 10d:n4/0% 1d:n22/36% 3d:n18/11% 5d:n14/14%
- **gold-jump-hazard-regime-flat**: 32 open · 10d:n10/0% 1d:n28/32% 3d:n24/33% 5d:n20/20%
- **gold-jump-hazard-regime-thb**: 16 open · 10d:n5/0% 1d:n14/36% 3d:n12/33% 5d:n10/20%
- **gold-jump-hazard-regime-wide**: 32 open · 10d:n10/0% 1d:n28/32% 3d:n24/33% 5d:n20/20%
- **gold-paper-check**: 1 open · 10d:n1/0% 1d:n1/0% 3d:n1/0% 5d:n1/0%
- **gold-paper-oos**: 14 open · 10d:n6/0% 1d:n13/15% 3d:n11/18% 5d:n11/9%
- **gold-paper-oos-sm2t15mh730**: 13 open · 10d:n5/0% 1d:n12/17% 3d:n10/20% 5d:n10/10%
- **gold-paper-oos-vol**: 14 open · 10d:n6/0% 1d:n13/15% 3d:n11/18% 5d:n11/9%
- **set-buy-zone-ladder**: 50 open · 10d:n29/59% 5d:n37/54%
- trail overlay THB: trail3_cool LONG/long Δ-0.17 | trail3_hot LONG/long Δ-0.30 | trail3_perst LONG/long Δ+0.06
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +91.7%, BJC +37.6%, AWC +36.9%
- set-trail ZT8_stop: 30 long · top BJC +34.2%, CBG +33.8%, TISCO +29.7%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks
- **cash**: balances as-of per account; stale flagged >120d
