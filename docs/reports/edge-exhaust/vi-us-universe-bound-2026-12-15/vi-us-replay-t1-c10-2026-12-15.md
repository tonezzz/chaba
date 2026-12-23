# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.001, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +136.8% total (4.2y, CAGR +22.5%, maxDD -20.6%, Sharpe~0.89)
- Benchmark (EW US scored universe, gross): +109.1%
- Excess: +27.7pp
- Total costs paid: 9,358 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.97%
- Mean next-quarter return of universe (bench_3): +4.52%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | top-quintile | 16 | 999,000 | 1,000,000 | 1,000 | PFE, GILD, FCX, REGN, IP, COP, BLK, JNJ |
| 2022-09-30 | top-quintile | 16 | 947,601 | 98,769 | 99 | PFE, GILD, FCX, REGN, IP, BLK, JNJ, AMGN |
| 2022-12-31 | top-quintile | 17 | 1,115,710 | 220,270 | 220 | PFE, CSCO, REGN, GILD, IP, FCX, BMY, JNJ |
| 2023-03-31 | top-quintile | 18 | 1,177,832 | 231,637 | 232 | PFE, CSCO, GILD, REGN, IP, FCX, JNJ, AVGO |
| 2023-06-30 | gate | 7 | 1,205,176 | 1,019,239 | 1,019 | PFE, PSX, VLO, MPC, OXY, IP, COP |
| 2023-09-30 | gate | 6 | 1,378,673 | 196,578 | 197 | PFE, PSX, VLO, MPC, OXY, IP |
| 2023-12-31 | gate | 7 | 1,381,586 | 197,594 | 198 | PFE, VLO, PSX, XOM, MPC, OXY, IP |
| 2024-03-31 | top-quintile | 18 | 1,646,257 | 1,006,859 | 1,007 | PFE, CVX, XOM, PSX, VLO, CSCO, MPC, OXY |
| 2024-06-30 | gate | 5 | 1,594,120 | 1,184,917 | 1,185 | VLO, MPC, PSX, COP, OXY |
| 2024-09-30 | gate | 5 | 1,464,694 | 36,248 | 36 | VLO, MPC, PSX, COP, OXY |
| 2024-12-31 | gate | 5 | 1,307,123 | 25,874 | 26 | VLO, MPC, PSX, COP, OXY |
| 2025-03-31 | gate | 5 | 1,385,999 | 17,332 | 17 | VLO, MPC, PSX, COP, OXY |
| 2025-06-30 | gate | 8 | 1,348,383 | 505,851 | 506 | HAL, COP, CVX, VLO, MPC, PFE, OXY, PSX |
| 2025-09-30 | gate | 6 | 1,545,383 | 389,956 | 390 | COP, VLO, MPC, PFE, OXY, PSX |
| 2025-12-31 | gate | 6 | 1,461,324 | 40,064 | 40 | COP, VLO, MPC, PFE, OXY, PSX |
| 2026-03-31 | top-quintile | 18 | 2,096,346 | 1,981,794 | 1,982 | SLB, UNH, ADBE, ABT, HAL, MRK, CSCO, PG |
| 2026-06-30 | top-quintile | 18 | 2,148,157 | 705,868 | 706 | GILD, ADBE, JNJ, MRK, BMY, NKE, PG, SLB |
| 2026-09-30 | top-quintile | 18 | 2,368,085 | 499,256 | 499 | ADBE, GILD, NKE, JNJ, PG, BMY, HD, MRK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
