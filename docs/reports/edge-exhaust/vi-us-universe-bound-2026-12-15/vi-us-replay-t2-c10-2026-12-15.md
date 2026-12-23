# VI paper rule-faithful replay — 2026-12-15

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "cost_rt": 0.001, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "US"}`

## Result

- Portfolio: +140.3% total (4.2y, CAGR +22.9%, maxDD -5.4%, Sharpe~1.52)
- Benchmark (EW US scored universe, gross): +134.9%
- Excess: +5.4pp
- Total costs paid: 8,867 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +5.56%
- Mean next-quarter return of universe (bench_3): +5.30%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 19 | 999,000 | 1,000,000 | 1,000 | PHM, NUE, STLD, DOW, WY, COIN, MMM, DGX |
| 2022-09-30 | gate | 22 | 958,140 | 222,475 | 222 | PHM, DOW, NUE, WY, HON, LYB, DGX, MMM |
| 2022-12-31 | gate | 16 | 1,122,315 | 391,478 | 391 | COIN, DOW, WY, NUE, MMM, LYB, BBY, WSM |
| 2023-03-31 | gate | 17 | 1,232,764 | 112,649 | 113 | WY, PFE, DOW, MMM, DGX, BBY, NUE, WSM |
| 2023-06-30 | gate | 22 | 1,210,667 | 660,837 | 661 | PFE, MOS, PSX, VLO, MPC, NUE, STLD, DOW |
| 2023-09-30 | gate | 20 | 1,274,445 | 212,130 | 212 | PFE, MOS, PSX, NUE, VLO, STLD, MPC, DOW |
| 2023-12-31 | gate | 17 | 1,386,304 | 325,573 | 326 | PFE, MOS, VLO, PSX, XOM, NUE, MPC, STLD |
| 2024-03-31 | gate | 15 | 1,544,683 | 321,810 | 322 | PFE, MOS, DOW, VLO, NUE, CF, STLD, MRNA |
| 2024-06-30 | gate | 31 | 1,476,608 | 1,001,283 | 1,001 | NUE, VLO, STLD, ADM, MPC, PSX, CF, DVN |
| 2024-09-30 | gate | 28 | 1,525,234 | 184,081 | 184 | NUE, VLO, STLD, ADM, MPC, PSX, DVN, COP |
| 2024-12-31 | gate | 31 | 1,460,552 | 167,301 | 167 | NUE, VLO, STLD, ADM, MPC, PSX, DVN, COP |
| 2025-03-31 | gate | 32 | 1,528,763 | 242,027 | 242 | NUE, VLO, STLD, ADM, MPC, PSX, DVN, TROW |
| 2025-06-30 | gate | 28 | 1,562,831 | 668,575 | 669 | HAL, LEN, CF, CMCSA, PDD, COP, STLD, HPQ |
| 2025-09-30 | gate | 26 | 1,698,849 | 342,683 | 343 | UPS, CF, LEN, CMCSA, PDD, COP, HPQ, CNC |
| 2025-12-31 | gate | 27 | 1,712,564 | 253,717 | 254 | CF, EOG, LEN, CMCSA, SWKS, PDD, COP, HPQ |
| 2026-03-31 | gate | 25 | 2,077,043 | 733,358 | 733 | LEN, CMCSA, PDD, CF, HPQ, GIS, CNC, NUE |
| 2026-06-30 | gate | 21 | 2,234,837 | 1,268,561 | 1,269 | CTSH, PYPL, ACN, PDD, CMCSA, APA, IT, LULU |
| 2026-09-30 | gate | 19 | 2,402,962 | 758,264 | 758 | PYPL, PDD, CMCSA, LULU, GIS, HPQ, LEN, HIG |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
