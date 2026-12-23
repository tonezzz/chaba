# Portfolio pulse — 2026-12-16
generated 2026-12-16T07:16:32.245882+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,758/BG ≈ ฿59,680/BG → ~฿3,043,680; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (2026-08 settlement-synced, sync 0d old): 3 positions ≈ ฿161,239 — statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
  merged (all): BANPU 12,199@12.40=฿151,268, BLISS 71,018@0.14=฿9,943, WIN 100@0.29=฿29
- **Total est**: ฿4,071,365 — gold@spot + funds@NAV + cash + SET@cost-basis (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $100,000 vs $100,000 bench (2026-12-14); 14 names EW
  last picks: CMCSA(82.3), QCOM(80.0), INTU(79.8), NKE(77.7), ACN(77.0), ADBE(74.2), CRM(73.3), MRK(72.5)
- Scoreboard: 1 of 11 forward-tracked variants ahead of their benchmark; oldest forward window = 42d (2026-12-15)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-15T16:49:00): แท่ง รับ ฿59,400 / ขาย ฿59,600 · รูปพรรณ รับ ฿58,214 / ขาย ฿60,400 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-15 | 1.00 | 0.88 | 0.96 | 0.89 | 25 |
| THB abs2 | 2026-12-15 | 0.87 | 0.73 | 0.87 | 0.73 | 0 |

- **SET screen** (2026-12-15): idx_above=False, buy-zone 15 names: BANPU, BBL, COM7, CRC, KBANK, KCE, KKP, KTB, OR, PTT, RATCH, SCB, TCAP, TISCO, TTB
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-14 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| BANPU BZ | 12.40 | BUY_ZONE | +30.3% | 12.03/11.66/11.28 | 12.77/13.14/13.52 |
| BBL BZ | 180.50 | BUY_ZONE | +0.5% | 175.09/169.67/164.25 | 185.91/191.33/196.75 |
| COM7 BZ | 30.60 | BUY_ZONE | +10.3% | 29.68/28.76/27.85 | 31.52/32.44/33.35 |
| CRC BZ | 29.80 | BUY_ZONE | +19.3% | 28.91/28.01/27.12 | 30.69/31.59/32.48 |
| KBANK BZ | 248.00 | BUY_ZONE | +11.2% | 240.56/233.12/225.68 | 255.44/262.88/270.32 |
| KCE BZ | 55.75 | BUY_ZONE | +25.4% | 54.08/52.40/50.73 | 57.42/59.10/60.77 |
| KKP BZ | 106.00 | BUY_ZONE | +7.7% | 102.82/99.64/96.46 | 109.18/112.36/115.54 |
| KTB BZ | 43.10 | BUY_ZONE | +10.3% | 41.81/40.51/39.22 | 44.39/45.69/46.98 |
| OR BZ | 12.45 | BUY_ZONE | +0.0% | 12.08/11.70/11.33 | 12.82/13.20/13.57 |
| PTT BZ | 37.90 | BUY_ZONE | +0.2% | 36.76/35.63/34.49 | 39.04/40.17/41.31 |
| RATCH BZ | 35.90 | BUY_ZONE | +5.6% | 34.82/33.75/32.67 | 36.98/38.05/39.13 |
| SCB BZ | 153.50 | BUY_ZONE | +4.4% | 148.89/144.29/139.69 | 158.11/162.71/167.32 |
| TCAP BZ | 77.75 | BUY_ZONE | +10.7% | 75.42/73.08/70.75 | 80.08/82.42/84.75 |
| TISCO BZ | 125.50 | BUY_ZONE | +4.1% | 121.73/117.97/114.20 | 129.27/133.03/136.80 |
| TTB BZ | 2.60 | BUY_ZONE | +0.2% | 2.52/2.44/2.37 | 2.68/2.76/2.83 |
| AEONTS VI | 90.25 | BELOW | -5.3% | 87.54/84.83/82.13 | 92.96/95.67/98.37 |
| BBL VI | 180.50 | BUY_ZONE | +0.5% | 175.09/169.67/164.25 | 185.91/191.33/196.75 |
| RCL VI | 38.10 | BUY_ZONE | +4.3% | 36.96/35.81/34.67 | 39.24/40.39/41.53 |
| SIRI VI | 1.44 | BELOW | -0.4% | 1.40/1.35/1.31 | 1.48/1.53/1.57 |
| SPALI VI | 15.25 | BELOW | -5.1% | 14.79/14.33/13.88 | 15.71/16.16/16.62 |
| TOP VI | 53.25 | BELOW | -4.6% | 51.65/50.05/48.46 | 54.85/56.45/58.04 |

### Advisors — forecast benchmark (2026-12-15T12:35)
33 predictions / 1 resolutions on file
- **gold-bias-ladder-trend**: 4 open · 12h:n1/0%
- trail overlay THB: trail3_cool LONG/long Δ-0.12 | trail3_hot LONG/long Δ-0.25 | trail3_perst LONG/long Δ+0.08
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 38 long · top KBANK +87.9%, AWC +44.1%, BJC +34.8%
- set-trail ZT8_stop: 28 long · top BJC +31.5%, CBG +30.3%, OSP +29.4%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
- **cash**: balances as-of per account; stale flagged >120d
