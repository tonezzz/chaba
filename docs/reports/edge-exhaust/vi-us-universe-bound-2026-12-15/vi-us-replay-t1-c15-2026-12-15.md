# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.0015, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +136.1% total (4.2y, CAGR +22.4%, maxDD -20.6%, Sharpe~0.89)
- Benchmark (EW US scored universe, gross): +109.1%
- Excess: +27.0pp
- Total costs paid: 14,019 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.97%
- Mean next-quarter return of universe (bench_3): +4.52%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | top-quintile | 16 | 998,500 | 1,000,000 | 1,500 | PFE, GILD, FCX, REGN, IP, COP, BLK, JNJ |
| 2022-09-30 | top-quintile | 16 | 947,052 | 98,925 | 148 | PFE, GILD, FCX, REGN, IP, BLK, JNJ, AMGN |
| 2022-12-31 | top-quintile | 17 | 1,114,961 | 220,180 | 330 | PFE, CSCO, REGN, GILD, IP, FCX, BMY, JNJ |
| 2023-03-31 | top-quintile | 18 | 1,176,932 | 231,548 | 347 | PFE, CSCO, GILD, REGN, IP, FCX, JNJ, AVGO |
| 2023-06-30 | gate | 7 | 1,203,749 | 1,018,561 | 1,528 | PFE, PSX, VLO, MPC, OXY, IP, COP |
| 2023-09-30 | gate | 6 | 1,377,016 | 196,429 | 295 | PFE, PSX, VLO, MPC, OXY, IP |
| 2023-12-31 | gate | 7 | 1,379,826 | 197,455 | 296 | PFE, VLO, PSX, XOM, MPC, OXY, IP |
| 2024-03-31 | top-quintile | 18 | 1,643,676 | 1,005,687 | 1,509 | PFE, CVX, XOM, PSX, VLO, CSCO, MPC, OXY |
| 2024-06-30 | gate | 5 | 1,591,013 | 1,183,422 | 1,775 | VLO, MPC, PSX, COP, OXY |
| 2024-09-30 | gate | 5 | 1,461,772 | 36,546 | 55 | VLO, MPC, PSX, COP, OXY |
| 2024-12-31 | gate | 5 | 1,304,501 | 25,831 | 39 | VLO, MPC, PSX, COP, OXY |
| 2025-03-31 | gate | 5 | 1,383,211 | 17,305 | 26 | VLO, MPC, PSX, COP, OXY |
| 2025-06-30 | gate | 8 | 1,345,418 | 504,842 | 757 | HAL, COP, CVX, VLO, MPC, PFE, OXY, PSX |
| 2025-09-30 | gate | 6 | 1,541,827 | 389,171 | 584 | COP, VLO, MPC, PFE, OXY, PSX |
| 2025-12-31 | gate | 6 | 1,457,931 | 40,107 | 60 | COP, VLO, MPC, PFE, OXY, PSX |
| 2026-03-31 | top-quintile | 18 | 2,090,498 | 1,977,221 | 2,966 | SLB, UNH, ADBE, ABT, HAL, MRK, CSCO, PG |
| 2026-06-30 | top-quintile | 18 | 2,141,837 | 704,562 | 1,057 | GILD, ADBE, JNJ, MRK, BMY, NKE, PG, SLB |
| 2026-09-30 | top-quintile | 18 | 2,360,905 | 497,967 | 747 | ADBE, GILD, NKE, JNJ, PG, BMY, HD, MRK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
