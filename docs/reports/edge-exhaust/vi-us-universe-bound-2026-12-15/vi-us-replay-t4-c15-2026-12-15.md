# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.0015, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +149.4% total (4.2y, CAGR +24.0%, maxDD -5.4%, Sharpe~1.67)
- Benchmark (EW US scored universe, gross): +122.2%
- Excess: +27.2pp
- Total costs paid: 14,172 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.79%
- Mean next-quarter return of universe (bench_3): +5.01%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 59 | 998,500 | 1,000,000 | 1,500 | SIG, MKSI, PHM, WLK, TEX, OC, ARCB, WHR |
| 2022-09-30 | gate | 64 | 946,619 | 136,160 | 204 | MKSI, PHM, SIG, WLK, KFY, WHR, AMG, DOW |
| 2022-12-31 | gate | 53 | 1,111,415 | 288,915 | 433 | MKSI, THO, SIG, WLK, KFY, WHR, ARCB, COIN |
| 2023-03-31 | gate | 56 | 1,200,542 | 160,273 | 240 | MKSI, THO, WHR, KLIC, SIG, KFY, STEP, WLK |
| 2023-06-30 | gate | 69 | 1,265,355 | 589,860 | 885 | DINO, PBF, MATX, PFE, MOS, PSX, THO, KFY |
| 2023-09-30 | gate | 61 | 1,330,123 | 232,458 | 349 | PFE, DINO, MOS, PBF, MATX, KLIC, THO, PSX |
| 2023-12-31 | gate | 49 | 1,521,975 | 420,494 | 631 | PFE, PBF, DINO, MOS, KLIC, CALM, MATX, BTU |
| 2024-03-31 | gate | 47 | 1,674,517 | 290,000 | 435 | PFE, MOS, DINO, PBF, MATX, CALM, BTU, CRC |
| 2024-06-30 | gate | 114 | 1,608,509 | 1,144,543 | 1,717 | SIG, CRC, PBF, NUE, FHI, ASO, AMG, BTU |
| 2024-09-30 | gate | 99 | 1,718,133 | 362,683 | 544 | SIG, CRC, PBF, NUE, LPG, AMG, VLO, ASO |
| 2024-12-31 | gate | 100 | 1,696,438 | 341,287 | 512 | SIG, NUE, LPG, CRC, PBF, VLO, ASO, CHRD |
| 2025-03-31 | gate | 122 | 1,626,085 | 406,600 | 610 | SIG, PII, TEX, CRC, NUE, LPG, PBF, BTU |
| 2025-06-30 | gate | 99 | 1,688,475 | 720,530 | 1,081 | SHOO, LPG, HAL, CRI, WU, CNR, ASO, MATX |
| 2025-09-30 | gate | 90 | 1,886,862 | 441,999 | 663 | WU, CRI, MATX, CNR, ASO, UFPI, HRMY, UPS |
| 2025-12-31 | gate | 94 | 1,918,322 | 374,589 | 562 | CALM, WU, CRI, UFPI, CNR, ASO, MATX, CF |
| 2026-03-31 | gate | 96 | 2,167,531 | 580,687 | 871 | CALM, WU, CRI, MOH, UFPI, ASO, CNR, CBT |
| 2026-06-30 | gate | 72 | 2,426,636 | 1,311,328 | 1,967 | G, CTSH, PYPL, ACN, INGR, WU, APAM, CALM |
| 2026-09-30 | gate | 72 | 2,494,226 | 645,351 | 968 | G, PYPL, WU, CALM, INGR, APAM, EEFT, BYD |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
