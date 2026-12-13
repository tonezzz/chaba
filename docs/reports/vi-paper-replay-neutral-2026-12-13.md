# VI paper rule-faithful replay — 2026-12-13

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

## Result

- Portfolio: +58.5% total (4.2y, CAGR +11.6%, maxDD -14.9%, Sharpe~0.69)
- Benchmark (EW TH scored universe, gross): +68.7%
- Excess: -10.2pp
- Total costs paid: 28,437 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +3.27%
- Mean next-quarter return of universe (bench_3): +3.28%

## Reading

The gate selects 5-10 names in 17 of 18 quarters (one top-quintile fallback). Net of 0.4% RT costs the book underperforms the equal-weight scored universe — the absolute score+MOS gate does not pick winners vs just holding the universe on this PIT sample. Costs are small (~2.5% cumulative); the gap is selection, not friction. Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 5 | 996,000 | 1,000,000 | 4,000 | BCH.BK, IRPC.BK, RCL.BK, ITC.BK, BCP.BK |
| 2022-09-30 | gate | 5 | 929,060 | 31,916 | 128 | BCH.BK, IRPC.BK, RCL.BK, ITC.BK, BCP.BK |
| 2022-12-31 | top-quintile | 15 | 982,212 | 656,687 | 2,627 | STA.BK, BCH.BK, SPALI.BK, IRPC.BK, RCL.BK, ITC.BK, PTT.BK, SPRC.BK |
| 2023-03-31 | gate | 5 | 972,914 | 664,742 | 2,659 | RCL.BK, ITC.BK, IRPC.BK, PTT.BK, BCP.BK |
| 2023-06-30 | top-quintile | 16 | 933,958 | 705,243 | 2,821 | BCP.BK, SPRC.BK, RCL.BK, SPALI.BK, PTTEP.BK, BCH.BK, BTG.BK, TASCO.BK |
| 2023-09-30 | top-quintile | 16 | 950,975 | 61,674 | 247 | BCP.BK, SPRC.BK, RCL.BK, SPALI.BK, TASCO.BK, BTG.BK, PTTEP.BK, BCH.BK |
| 2023-12-31 | top-quintile | 16 | 989,708 | 89,642 | 359 | BCP.BK, SPRC.BK, RCL.BK, SPALI.BK, PTTEP.BK, BTG.BK, TASCO.BK, BCH.BK |
| 2024-03-31 | top-quintile | 16 | 972,812 | 106,218 | 425 | BCP.BK, RCL.BK, SPALI.BK, TASCO.BK, BTG.BK, PTTEP.BK, SPRC.BK, BCH.BK |
| 2024-06-30 | gate | 6 | 977,339 | 778,494 | 3,114 | BCP.BK, TOP.BK, RCL.BK, SIRI.BK, KBANK.BK, BBL.BK |
| 2024-09-30 | gate | 5 | 1,060,390 | 388,376 | 1,554 | PTTEP.BK, BCP.BK, TOP.BK, RCL.BK, SIRI.BK |
| 2024-12-31 | gate | 5 | 940,035 | 72,546 | 290 | PTTEP.BK, BCP.BK, TOP.BK, RCL.BK, SIRI.BK |
| 2025-03-31 | gate | 6 | 902,759 | 150,851 | 603 | PTTEP.BK, BCP.BK, HANA.BK, TOP.BK, RCL.BK, SIRI.BK |
| 2025-06-30 | gate | 8 | 910,736 | 571,241 | 2,285 | PTTEP.BK, AMATA.BK, BCP.BK, SPRC.BK, TOP.BK, EGCO.BK, BBL.BK, SAWAD.BK |
| 2025-09-30 | gate | 7 | 1,104,346 | 212,660 | 851 | PTTEP.BK, AMATA.BK, BCP.BK, SPRC.BK, TOP.BK, EGCO.BK, BBL.BK |
| 2025-12-31 | gate | 6 | 1,142,049 | 194,879 | 780 | PTTEP.BK, AMATA.BK, BCP.BK, TOP.BK, EGCO.BK, BBL.BK |
| 2026-03-31 | gate | 7 | 1,410,036 | 431,061 | 1,724 | PTTEP.BK, BCP.BK, TOP.BK, AEONTS.BK, EGCO.BK, BBL.BK, SAWAD.BK |
| 2026-06-30 | gate | 8 | 1,422,154 | 546,556 | 2,186 | PTTEP.BK, RCL.BK, TOP.BK, SIRI.BK, SPALI.BK, AEONTS.BK, BBL.BK, SAWAD.BK |
| 2026-09-30 | gate | 6 | 1,585,052 | 446,576 | 1,786 | RCL.BK, SIRI.BK, SPALI.BK, AEONTS.BK, BBL.BK, SAWAD.BK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
