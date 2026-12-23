# Portfolio pulse — 2026-12-23
generated 2026-12-23T07:18:26.892867+07:00 · read-only aggregation (OPS-2547)

## Real money (THB)
- **Gold BG**: 51 BG held (23 lots, avg $2,117/BG) — mark $1,712/BG ≈ ฿58,246/BG → ~฿2,970,546; bias **HOLD**, sell_window=off, zone=unknown, floor=below
- **USD lots**: none (proceeds convert to THB)
- **KAsset funds** (202610): K-WPBALANCED 39,042u@10.3711≈฿404,911 + K-FIXED-A 18,235u@14.0845≈฿256,828 — total ฿661,739 (unrealized 2,121)
- **Cash**: ฿365,946 across 9 accounts (2 stale >120d)
- **SET equity** (2026-08 settlement-synced, sync 0d old): 3 positions ≈ ฿158,187 — statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
  merged (all): BANPU 12,199@12.15=฿148,218, BLISS 71,018@0.14=฿9,943, WIN 100@0.27=฿27
- **Total est**: ฿3,998,231 — gold@spot + funds@NAV + cash + SET@cost-basis (see set_equity.coverage)

## Paper books
- **VI-TH**: NAV ฿998,498 vs ฿1,000,000 bench (2026-12-13); 6 positions; kill=alive
  AEONTS.BK ฿166,417, BBL.BK ฿166,417, RCL.BK ฿166,417, SIRI.BK ฿166,417, SPALI.BK ฿166,417, TOP.BK ฿166,417
- **VI-US**: NAV $102,192 vs $100,000 bench (2026-12-20); 14 names EW
  last picks: CMCSA(82.3), INTU(79.8), QCOM(78.9), NKE(78.1), ACN(77.5), ADBE(74.3), CRM(73.8), MRK(72.8)
- Scoreboard: 14 of 20 forward-tracked variants ahead of their benchmark; oldest forward window = 46d; 3 still insufficient data (2026-12-20)

## Signals
- **Thai gold 96.5%** (สมาคมค้าทองคำ 2026-12-22T17:10:00): แท่ง รับ ฿57,850 / ขาย ฿58,050 · รูปพรรณ รับ ฿56,698 / ขาย ฿58,850 ต่อบาท
| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |
|---|---|---|---|---|---|---|
| USD abs2 | 2026-12-22 | 0.21 | 0.26 | 0.23 | 0.23 | 0 |
| THB abs2 | 2026-12-22 | 0.91 | 0.29 | 0.45 | 0.30 | 0 |

- **SET screen** (2026-12-22): idx_above=False, buy-zone 13 names: AWC, BANPU, BDMS, BH, BJC, CPALL, EGCO, KBANK, OSP, RATCH, SCB, TISCO, TU
  ⚠ index below sma200 — hostile regime for new buy-zone entries (2023+ replay −0.9%/trade, 26% win); size small, prefer wide rungs

### SET ladders (2026-12-21 EOD) — bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px (mechanical); px=None -> outside screen universe
| name | px | zone | dist SMA200 | bids -3/-6/-9% | offers +3/+6/+9% |
|---|---|---|---|---|---|
| AWC BZ | 3.04 | BUY_ZONE | +12.5% | 2.95/2.86/2.77 | 3.13/3.22/3.31 |
| BANPU BZ | 12.15 | BUY_ZONE | +25.8% | 11.79/11.42/11.06 | 12.51/12.88/13.24 |
| BDMS BZ | 20.35 | BUY_ZONE | +4.9% | 19.74/19.13/18.52 | 20.96/21.57/22.18 |
| BH BZ | 186.00 | BUY_ZONE | +0.3% | 180.42/174.84/169.26 | 191.58/197.16/202.74 |
| BJC BZ | 21.50 | BUY_ZONE | +31.2% | 20.86/20.21/19.57 | 22.14/22.79/23.44 |
| CPALL BZ | 50.50 | BUY_ZONE | +8.3% | 48.98/47.47/45.95 | 52.02/53.53/55.05 |
| EGCO BZ | 132.00 | BUY_ZONE | +6.6% | 128.04/124.08/120.12 | 135.96/139.92/143.88 |
| KBANK BZ | 245.00 | BUY_ZONE | +9.5% | 237.65/230.30/222.95 | 252.35/259.70/267.05 |
| OSP BZ | 20.80 | BUY_ZONE | +24.0% | 20.18/19.55/18.93 | 21.42/22.05/22.67 |
| RATCH BZ | 34.40 | BUY_ZONE | +0.9% | 33.37/32.34/31.30 | 35.43/36.46/37.50 |
| SCB BZ | 152.50 | BUY_ZONE | +3.6% | 147.92/143.35/138.78 | 157.08/161.65/166.23 |
| TISCO BZ | 124.50 | BUY_ZONE | +3.1% | 120.77/117.03/113.30 | 128.24/131.97/135.71 |
| TU BZ | 13.90 | BUY_ZONE | +13.7% | 13.48/13.07/12.65 | 14.32/14.73/15.15 |
| AEONTS VI | 89.00 | BELOW | -6.4% | 86.33/83.66/80.99 | 91.67/94.34/97.01 |
| BBL VI | 178.50 | BELOW | -0.7% | 173.14/167.79/162.44 | 183.86/189.21/194.57 |
| RCL VI | 39.60 | ABOVE | +7.8% | 38.41/37.22/36.04 | 40.79/41.98/43.16 |
| SIRI VI | 1.43 | BELOW | -1.0% | 1.39/1.34/1.30 | 1.47/1.52/1.56 |
| SPALI VI | 15.20 | BELOW | -5.1% | 14.74/14.29/13.83 | 15.66/16.11/16.57 |
| TOP VI | 53.50 | BELOW | -4.2% | 51.89/50.29/48.69 | 55.11/56.71/58.32 |

### Advisors — forecast benchmark (2026-12-22T01:11)
200 predictions / 268 resolutions on file
- **dr80-buy-zone-ladder**: 11 open · no resolved yet
- **gold-bias-ladder-trend**: 12 open · 12h:n8/25% 1d:n14/0% 3d:n12/17% 5d:n8/25%
- **gold-jump-hazard-regime**: 16 open · 1d:n12/25% 3d:n8/25% 5d:n4/25%
- **gold-jump-hazard-regime-beargate**: 16 open · 1d:n12/17% 3d:n8/25% 5d:n4/25%
- **gold-jump-hazard-regime-bearveto**: 16 open · 1d:n12/17% 3d:n8/25% 5d:n4/25%
- **gold-jump-hazard-regime-extgate**: 10 open · 1d:n6/67% 3d:n2/0%
- **gold-jump-hazard-regime-extgate-bearveto**: 10 open · 1d:n6/33% 3d:n2/0%
- **gold-jump-hazard-regime-extgate-gdxgate**: 10 open · 1d:n6/33% 3d:n2/0%
- **gold-jump-hazard-regime-flat**: 16 open · 1d:n12/25% 3d:n8/25% 5d:n4/25%
- **gold-jump-hazard-regime-thb**: 8 open · 1d:n6/17% 3d:n4/25% 5d:n2/50%
- **gold-jump-hazard-regime-wide**: 16 open · 1d:n12/25% 3d:n8/25% 5d:n4/25%
- **gold-paper-check**: 1 open · 1d:n1/0%
- **gold-paper-oos**: 8 open · 1d:n7/0% 3d:n6/17% 5d:n4/25%
- **gold-paper-oos-sm2t15mh730**: 7 open · 1d:n6/0% 3d:n5/20% 5d:n3/33%
- **gold-paper-oos-vol**: 8 open · 1d:n7/0% 3d:n6/17% 5d:n4/25%
- **set-buy-zone-ladder**: 30 open · 5d:n21/52%
- trail overlay THB: trail3_cool LONG/long Δ-0.14 | trail3_hot LONG/long Δ-0.27 | trail3_perst LONG/long Δ+0.07
- trail overlay USD: trail3_cool LONG/long Δ+0.12 | trail3_hot LONG/long Δ+0.18 | trail3_perst LONG/long Δ+0.28
- set-trail ZT12_stop: 37 long · top KBANK +85.6%, AWC +36.9%, BJC +33.5%
- set-trail ZT8_stop: 29 long · top CBG +33.3%, BJC +30.3%, TISCO +27.7%
- scoreboard: ada-cms `market-theory-benchmark`

## Coverage notes
- **etoro**: catalog only — no account access
- **set_equity**: statement baseline + settlement fills after 2026-08-31; accounts merged; corporate actions not captured; px from set50 screen where covered else statement marks
- **cash**: balances as-of per account; stale flagged >120d
