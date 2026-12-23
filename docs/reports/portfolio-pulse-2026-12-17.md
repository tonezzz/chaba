# Portfolio pulse — 2026-12-17
generated 2026-12-17T07:18:27.037146+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,741/BG ≈ ฿59,114/BG → ~฿3,014,814; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (2026-08 settlement-synced, sync 0d old): 3 positions ≈ ฿158,798 — statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
  merged (all): BANPU 12,199@12.20=฿148,828, BLISS 71,018@0.14=฿9,943, WIN 100@0.28=฿28
- **Total est**: ฿4,042,499 — gold@spot + funds@NAV + cash + SET@cost-basis (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $100,000 vs $100,000 bench (2026-12-14); 14 names EW
  last picks: CMCSA(82.3), QCOM(80.0), INTU(79.8), NKE(77.7), ACN(77.0), ADBE(74.2), CRM(73.3), MRK(72.5)
- Scoreboard: 1 of 11 forward-tracked variants ahead of their benchmark; oldest forward window = 42d (2026-12-15)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-16T15:40:00): แท่ง รับ ฿58,900 / ขาย ฿59,100 · รูปพรรณ รับ ฿57,729 / ขาย ฿59,900 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-16 | 1.00 | 0.88 | 0.96 | 0.88 | 26 |
| THB abs2 | 2026-12-16 | 0.51 | 0.73 | 0.75 | 0.73 | 0 |

- **SET screen** (2026-12-16): idx_above=False, buy-zone 16 names: BANPU, BDMS, BJC, COM7, CPALL, CRC, KBANK, KCE, KKP, KTB, RATCH, RCL, SCB, TCAP, TISCO
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-15 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| BANPU BZ | 12.20 | BUY_ZONE | +27.7% | 11.83/11.47/11.10 | 12.57/12.93/13.30 |
| BDMS BZ | 20.70 | BUY_ZONE | +6.6% | 20.08/19.46/18.84 | 21.32/21.94/22.56 |
| BJC BZ | 21.15 | BUY_ZONE | +29.7% | 20.52/19.88/19.25 | 21.78/22.42/23.05 |
| COM7 BZ | 30.20 | BUY_ZONE | +8.8% | 29.29/28.39/27.48 | 31.11/32.01/32.92 |
| CPALL BZ | 51.00 | BUY_ZONE | +9.4% | 49.47/47.94/46.41 | 52.53/54.06/55.59 |
| CRC BZ | 30.30 | BUY_ZONE | +21.0% | 29.39/28.48/27.57 | 31.21/32.12/33.03 |
| KBANK BZ | 243.00 | BUY_ZONE | +8.9% | 235.71/228.42/221.13 | 250.29/257.58/264.87 |
| KCE BZ | 56.25 | BUY_ZONE | +26.0% | 54.56/52.88/51.19 | 57.94/59.62/61.31 |
| KKP BZ | 104.00 | BUY_ZONE | +5.5% | 100.88/97.76/94.64 | 107.12/110.24/113.36 |
| KTB BZ | 42.60 | BUY_ZONE | +8.9% | 41.32/40.04/38.77 | 43.88/45.16/46.43 |
| RATCH BZ | 35.70 | BUY_ZONE | +4.9% | 34.63/33.56/32.49 | 36.77/37.84/38.91 |
| RCL BZ | 38.00 | BUY_ZONE | +3.9% | 36.86/35.72/34.58 | 39.14/40.28/41.42 |
| SCB BZ | 151.00 | BUY_ZONE | +2.7% | 146.47/141.94/137.41 | 155.53/160.06/164.59 |
| TCAP BZ | 77.75 | BUY_ZONE | +10.5% | 75.42/73.08/70.75 | 80.08/82.42/84.75 |
| TISCO BZ | 124.00 | BUY_ZONE | +2.8% | 120.28/116.56/112.84 | 127.72/131.44/135.16 |
| TU BZ | 13.90 | BUY_ZONE | +13.9% | 13.48/13.07/12.65 | 14.32/14.73/15.15 |
| AEONTS VI | 89.25 | BELOW | -6.3% | 86.57/83.89/81.22 | 91.93/94.61/97.28 |
| BBL VI | 178.50 | BELOW | -0.6% | 173.14/167.79/162.44 | 183.86/189.21/194.57 |
| RCL VI | 38.00 | BUY_ZONE | +3.9% | 36.86/35.72/34.58 | 39.14/40.28/41.42 |
| SIRI VI | 1.42 | BELOW | -1.8% | 1.38/1.33/1.29 | 1.46/1.51/1.55 |
| SPALI VI | 15.15 | BELOW | -5.7% | 14.70/14.24/13.79 | 15.60/16.06/16.51 |
| TOP VI | 52.50 | BELOW | -5.9% | 50.92/49.35/47.77 | 54.08/55.65/57.23 |

### Advisors — forecast benchmark (2026-12-16T03:28)
57 predictions / 12 resolutions on file
- **gold-bias-ladder-trend**: 6 open · 12h:n3/33% 1d:n4/0%
- **gold-paper-oos**: 3 open · 1d:n2/0%
- **gold-paper-oos-sm2t15mh730**: 2 open · 1d:n1/0%
- **gold-paper-oos-vol**: 3 open · 1d:n2/0%
- trail overlay THB: trail3_cool LONG/long Δ-0.14 | trail3_hot LONG/long Δ-0.27 | trail3_perst LONG/long Δ+0.06
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 38 long · top KBANK +84.1%, AWC +43.2%, COM7 +31.9%
- set-trail ZT8_stop: 28 long · top CBG +29.8%, OSP +28.8%, TISCO +27.2%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
- **cash**: balances as-of per account; stale flagged >120d
