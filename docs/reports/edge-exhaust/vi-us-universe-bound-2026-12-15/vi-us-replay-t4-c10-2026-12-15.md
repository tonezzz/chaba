# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.001, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +150.1% total (4.2y, CAGR +24.1%, maxDD -5.3%, Sharpe~1.68)
- Benchmark (EW US scored universe, gross): +122.2%
- Excess: +28.0pp
- Total costs paid: 9,460 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.79%
- Mean next-quarter return of universe (bench_3): +5.01%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 59 | 999,000 | 1,000,000 | 1,000 | SIG, MKSI, PHM, WLK, TEX, OC, ARCB, WHR |
| 2022-09-30 | gate | 64 | 947,188 | 135,871 | 136 | MKSI, PHM, SIG, WLK, KFY, WHR, AMG, DOW |
| 2022-12-31 | gate | 53 | 1,112,215 | 289,063 | 289 | MKSI, THO, SIG, WLK, KFY, WHR, ARCB, COIN |
| 2023-03-31 | gate | 56 | 1,201,475 | 160,285 | 160 | MKSI, THO, WHR, KLIC, SIG, KFY, STEP, WLK |
| 2023-06-30 | gate | 69 | 1,266,629 | 590,240 | 590 | DINO, PBF, MATX, PFE, MOS, PSX, THO, KFY |
| 2023-09-30 | gate | 61 | 1,331,563 | 232,589 | 233 | PFE, DINO, MOS, PBF, MATX, KLIC, THO, PSX |
| 2023-12-31 | gate | 49 | 1,523,816 | 420,908 | 421 | PFE, PBF, DINO, MOS, KLIC, CALM, MATX, BTU |
| 2024-03-31 | gate | 47 | 1,676,668 | 290,258 | 290 | PFE, MOS, DINO, PBF, MATX, CALM, BTU, CRC |
| 2024-06-30 | gate | 114 | 1,611,154 | 1,145,872 | 1,146 | SIG, CRC, PBF, NUE, FHI, ASO, AMG, BTU |
| 2024-09-30 | gate | 99 | 1,721,100 | 363,097 | 363 | SIG, CRC, PBF, NUE, LPG, AMG, VLO, ASO |
| 2024-12-31 | gate | 100 | 1,699,541 | 341,776 | 342 | SIG, NUE, LPG, CRC, PBF, VLO, ASO, CHRD |
| 2025-03-31 | gate | 122 | 1,629,270 | 407,190 | 407 | SIG, PII, TEX, CRC, NUE, LPG, PBF, BTU |
| 2025-06-30 | gate | 99 | 1,692,136 | 721,849 | 722 | SHOO, LPG, HAL, CRI, WU, CNR, ASO, MATX |
| 2025-09-30 | gate | 90 | 1,891,132 | 442,806 | 443 | WU, CRI, MATX, CNR, ASO, UFPI, HRMY, UPS |
| 2025-12-31 | gate | 94 | 1,922,847 | 375,287 | 375 | CALM, WU, CRI, UFPI, CNR, ASO, MATX, CF |
| 2026-03-31 | gate | 96 | 2,172,911 | 581,947 | 582 | CALM, WU, CRI, MOH, UFPI, ASO, CNR, CBT |
| 2026-06-30 | gate | 72 | 2,433,281 | 1,314,403 | 1,314 | G, CTSH, PYPL, ACN, INGR, WU, APAM, CALM |
| 2026-09-30 | gate | 72 | 2,501,362 | 646,815 | 647 | G, PYPL, WU, CALM, INGR, APAM, EEFT, BYD |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
