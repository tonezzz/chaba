# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.001, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +160.8% total (4.2y, CAGR +25.3%, maxDD -4.9%, Sharpe~1.77)
- Benchmark (EW US scored universe, gross): +120.5%
- Excess: +40.3pp
- Total costs paid: 9,709 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +6.04%
- Mean next-quarter return of universe (bench_3): +4.93%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 38 | 999,000 | 1,000,000 | 1,000 | MKSI, PHM, WLK, TEX, OC, WHR, AMG, NUE |
| 2022-09-30 | gate | 40 | 958,683 | 148,194 | 148 | MKSI, PHM, WLK, WHR, AMG, DOW, OC, TEX |
| 2022-12-31 | gate | 34 | 1,135,497 | 320,843 | 321 | MKSI, THO, WLK, WHR, COIN, OC, DOW, WY |
| 2023-03-31 | gate | 39 | 1,228,127 | 164,530 | 165 | MKSI, THO, WHR, WLK, M, WY, PFE, AMG |
| 2023-06-30 | gate | 45 | 1,297,387 | 612,873 | 613 | DINO, PBF, PFE, MOS, PSX, THO, VLO, WLK |
| 2023-09-30 | gate | 39 | 1,342,404 | 272,269 | 272 | PFE, DINO, MOS, PBF, THO, PSX, WLK, NUE |
| 2023-12-31 | gate | 31 | 1,506,976 | 403,815 | 404 | PFE, PBF, DINO, MOS, VLO, PSX, XOM, WLK |
| 2024-03-31 | gate | 28 | 1,702,860 | 310,791 | 311 | PFE, MOS, DINO, PBF, WLK, AMG, DOW, M |
| 2024-06-30 | gate | 66 | 1,618,680 | 1,153,828 | 1,154 | PBF, NUE, FHI, AMG, VLO, STLD, CHRD, ADM |
| 2024-09-30 | gate | 60 | 1,718,404 | 311,410 | 311 | PBF, NUE, AMG, VLO, CHRD, STLD, ADM, MPC |
| 2024-12-31 | gate | 62 | 1,699,675 | 294,173 | 294 | NUE, PBF, VLO, CHRD, STLD, AMG, ADM, MPC |
| 2025-03-31 | gate | 73 | 1,714,251 | 409,078 | 409 | PII, TEX, NUE, PBF, OC, AMG, TOL, VLO |
| 2025-06-30 | gate | 58 | 1,783,710 | 707,724 | 708 | HAL, LEA, AMG, LEN, CMC, CF, CTVA, KBH |
| 2025-09-30 | gate | 50 | 1,952,537 | 480,714 | 481 | UFPI, UPS, CF, CTVA, LEN, AMG, CROX, KBH |
| 2025-12-31 | gate | 53 | 1,944,620 | 345,549 | 346 | UFPI, CF, MOH, EOG, LEN, CTVA, KBH, CROX |
| 2026-03-31 | gate | 55 | 2,228,918 | 642,829 | 643 | MOH, UFPI, CBT, FBIN, LEN, EEFT, CTVA, KBH |
| 2026-06-30 | gate | 45 | 2,520,240 | 1,400,226 | 1,400 | G, CTSH, PYPL, ACN, INGR, VNT, PDD, HOG |
| 2026-09-30 | gate | 45 | 2,608,449 | 730,284 | 730 | G, PYPL, INGR, EEFT, BYD, PDD, HOG, CTVA |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
