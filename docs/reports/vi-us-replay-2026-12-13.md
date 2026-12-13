# VI paper rule-faithful replay — 2026-12-13

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +132.5% total (4.2y, CAGR +22.1%, maxDD -20.8%, Sharpe~0.88)
- Benchmark (EW US scored universe, gross): +109.1%
- Excess: +23.4pp
- Total costs paid: 37,138 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.97%
- Mean next-quarter return of universe (bench_3): +4.52%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | top-quintile | 16 | 996,000 | 1,000,000 | 4,000 | PFE, GILD, FCX, REGN, IP, COP, BLK, JNJ |
| 2022-09-30 | top-quintile | 16 | 944,301 | 99,706 | 399 | PFE, GILD, FCX, REGN, IP, BLK, JNJ, AMGN |
| 2022-12-31 | top-quintile | 17 | 1,111,218 | 219,731 | 879 | PFE, CSCO, REGN, GILD, IP, FCX, BMY, JNJ |
| 2023-03-31 | top-quintile | 18 | 1,172,434 | 231,098 | 924 | PFE, CSCO, GILD, REGN, IP, FCX, JNJ, AVGO |
| 2023-06-30 | gate | 7 | 1,196,623 | 1,015,168 | 4,061 | PFE, PSX, VLO, MPC, OXY, IP, COP |
| 2023-09-30 | gate | 6 | 1,368,740 | 195,680 | 783 | PFE, PSX, VLO, MPC, OXY, IP |
| 2023-12-31 | gate | 7 | 1,371,042 | 196,758 | 787 | PFE, VLO, PSX, XOM, MPC, OXY, IP |
| 2024-03-31 | top-quintile | 18 | 1,630,807 | 999,835 | 3,999 | PFE, CVX, XOM, PSX, VLO, CSCO, MPC, OXY |
| 2024-06-30 | gate | 5 | 1,575,536 | 1,175,956 | 4,704 | VLO, MPC, PSX, COP, OXY |
| 2024-09-30 | gate | 5 | 1,447,216 | 38,024 | 152 | VLO, MPC, PSX, COP, OXY |
| 2024-12-31 | gate | 5 | 1,291,436 | 25,627 | 103 | VLO, MPC, PSX, COP, OXY |
| 2025-03-31 | gate | 5 | 1,369,318 | 17,171 | 69 | VLO, MPC, PSX, COP, OXY |
| 2025-06-30 | gate | 8 | 1,330,654 | 499,814 | 1,999 | HAL, COP, CVX, VLO, MPC, PFE, OXY, PSX |
| 2025-09-30 | gate | 6 | 1,524,128 | 385,262 | 1,541 | COP, VLO, MPC, PFE, OXY, PSX |
| 2025-12-31 | gate | 6 | 1,441,041 | 40,314 | 161 | COP, VLO, MPC, PFE, OXY, PSX |
| 2026-03-31 | top-quintile | 18 | 2,061,437 | 1,954,458 | 7,818 | SLB, UNH, ADBE, ABT, HAL, MRK, CSCO, PG |
| 2026-06-30 | top-quintile | 18 | 2,110,434 | 698,230 | 2,793 | GILD, ADBE, JNJ, MRK, BMY, NKE, PG, SLB |
| 2026-09-30 | top-quintile | 18 | 2,325,240 | 491,559 | 1,966 | ADBE, GILD, NKE, JNJ, PG, BMY, HD, MRK |

## Caveats

- US names have NO owner-snapshot fields (snapshot is TH .BK only):
  held_insiders/institutions/dividend_rate are absent → owner
  alignment runs partially neutral (ins_s=0.3 floor, div_s from
  PIT div_yield_ttm/div_consistency only). US scores are therefore
  not perfectly comparable to TH live scores.
- US_TICKERS is today's ~89-name large-cap list — survivorship bias
  is harsher than TH (today's winners only).

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
