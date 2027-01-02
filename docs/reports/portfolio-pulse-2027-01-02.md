# Portfolio pulse — 2027-01-02
generated 2027-01-02T07:16:45.980658+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 61 BG held (25 lots, avg $2,048/BG) — mark $1,697/BG ≈ ฿57,857/BG → ~฿3,529,277; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (4 stale >120d)
- **SET equity** (settrade-aihub-streaming, sync 1d old): 8 positions ≈ ฿156,177 — SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks — sync 1d old
  2039790 (Cash Balance): AEONTS 100@88.25=฿8,825, BANPU 7,199@12.05=฿86,748, BBL 100@193.50=฿19,350, BLISS 71,018@0.14=฿9,943, RCL 300@42.70=฿12,810, SPALI 500@15.35=฿7,675, TOP 200@54.00=฿10,800, WIN 100@0.27=฿27
- **Total est**: ฿4,713,139 — gold@spot + funds@NAV + cash + SET@mkt-marks (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $104,121 vs $100,000 bench (2026-12-27); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 20 of 38 forward-tracked variants ahead of their benchmark; oldest forward window = 59d; 1 still insufficient data (2027-01-01)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2027-01-01T09:01:00): แท่ง รับ ฿57,600 / ขาย ฿57,800 · รูปพรรณ รับ ฿56,441 / ขาย ฿58,600 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-31 | 0.02 | 0.02 | 0.02 | 0.02 | 0 |
| THB abs2 | 2026-12-31 | 0.94 | 0.09 | 0.35 | 0.12 | 0 |

- **SET screen** (2026-12-30): idx_above=False, buy-zone 5 names: BANPU, BEM, EGCO, GPSC, OSP
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-30 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| BANPU BZ | 12.05 | BUY_ZONE | +21.9% | 11.69/11.33/10.97 | 12.41/12.77/13.13 |
| BEM BZ | 6.78 | BUY_ZONE | +10.5% | 6.58/6.37/6.17 | 6.98/7.19/7.39 |
| EGCO BZ | 132.00 | BUY_ZONE | +6.4% | 128.04/124.08/120.12 | 135.96/139.92/143.88 |
| GPSC BZ | 47.80 | BUY_ZONE | +5.9% | 46.37/44.93/43.50 | 49.23/50.67/52.10 |
| OSP BZ | 20.05 | BUY_ZONE | +19.0% | 19.45/18.85/18.25 | 20.65/21.25/21.85 |
| AEONTS VI | 88.25 | BELOW | -6.9% | 85.60/82.95/80.31 | 90.90/93.55/96.19 |
| BBL VI | 193.50 | ABOVE | +7.3% | 187.69/181.89/176.09 | 199.31/205.11/210.92 |
| RCL VI | 42.70 | ABOVE | +15.1% | 41.42/40.14/38.86 | 43.98/45.26/46.54 |
| SIRI VI | 1.44 | BELOW | -0.0% | 1.40/1.35/1.31 | 1.48/1.53/1.57 |
| SPALI VI | 15.35 | BELOW | -3.5% | 14.89/14.43/13.97 | 15.81/16.27/16.73 |
| TOP VI | 54.00 | BELOW | -3.2% | 52.38/50.76/49.14 | 55.62/57.24/58.86 |

### Advisors — forecast benchmark (2027-01-01T01:14)
457 predictions / 1105 resolutions on file
- **dr80-buy-zone-ladder**: 22 open · no resolved yet
- **gold-bias-ladder-trend**: 23 open · 10d:n7/0% 12h:n22/32% 1d:n35/17% 3d:n29/21% 5d:n25/8%
- **gold-jump-hazard-regime**: 36 open · 10d:n14/0% 1d:n32/34% 3d:n28/29% 5d:n24/17%
- **gold-jump-hazard-regime-beargate**: 36 open · 10d:n14/0% 1d:n32/28% 3d:n28/18% 5d:n24/12%
- **gold-jump-hazard-regime-bearveto**: 36 open · 10d:n14/0% 1d:n32/28% 3d:n28/18% 5d:n24/12%
- **gold-jump-hazard-regime-extgate**: 30 open · 10d:n8/0% 1d:n26/46% 3d:n22/27% 5d:n18/17%
- **gold-jump-hazard-regime-extgate-bearveto**: 30 open · 10d:n8/0% 1d:n26/35% 3d:n22/14% 5d:n18/11%
- **gold-jump-hazard-regime-extgate-gdxgate**: 30 open · 10d:n8/0% 1d:n26/31% 3d:n22/9% 5d:n18/11%
- **gold-jump-hazard-regime-flat**: 36 open · 10d:n14/0% 1d:n32/34% 3d:n28/29% 5d:n24/17%
- **gold-jump-hazard-regime-thb**: 18 open · 10d:n7/0% 1d:n16/38% 3d:n14/29% 5d:n12/17%
- **gold-jump-hazard-regime-wide**: 36 open · 10d:n14/0% 1d:n32/34% 3d:n28/29% 5d:n24/17%
- **gold-paper-check**: 1 open · 10d:n1/0% 1d:n1/0% 3d:n1/0% 5d:n1/0%
- **gold-paper-oos**: 16 open · 10d:n8/0% 1d:n15/13% 3d:n13/15% 5d:n11/9%
- **gold-paper-oos-sm2t15mh730**: 15 open · 10d:n7/0% 1d:n14/14% 3d:n12/17% 5d:n10/10%
- **gold-paper-oos-sm3**: 3 open · 1d:n2/0%
- **gold-paper-oos-sm3mh730**: 3 open · 1d:n2/0%
- **gold-paper-oos-sm3t15**: 3 open · 1d:n2/0%
- **gold-paper-oos-vol**: 16 open · 10d:n8/0% 1d:n15/13% 3d:n13/15% 5d:n11/9%
- **set-buy-zone-ladder**: 52 open · 10d:n29/59% 5d:n39/56%
- trail overlay THB: trail3_cool LONG/long Δ-0.15 | trail3_hot LONG/long Δ-0.28 | trail3_perst LONG/long Δ+0.05
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +93.2%, KTB +36.9%, AWC +36.0%
- set-trail ZT8_stop: 30 long · top CBG +36.9%, BJC +31.2%, TISCO +29.7%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: SETtrade WMA streaming page via AI Hub eval_js (React store) + apigw REST portfolios/orders per account; broker book incl. corporate actions; prices = last streamed marks — sync 1d old
- **cash**: balances as-of per account; stale flagged >120d
