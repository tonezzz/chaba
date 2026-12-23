# VI paper rule-faithful replay — 2026-12-14

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "TH"}`

## Result

- Portfolio: -11.4% total (4.2y, CAGR -2.7%, maxDD -48.1%, Sharpe~-0.00)
- Benchmark (EW TH scored universe, gross): +6.3%
- Excess: -17.6pp
- Total costs paid: 25,997 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +0.18%
- Mean next-quarter return of universe (bench_3): +0.86%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 5 | 996,000 | 1,000,000 | 4,000 | PSL.BK, TTA.BK, SAT.BK, STGT.BK, AAI.BK |
| 2022-09-30 | gate | 5 | 854,695 | 228,467 | 914 | PSL.BK, TTA.BK, STGT.BK, AAI.BK, NER.BK |
| 2022-12-31 | top-quintile | 13 | 865,270 | 601,613 | 2,406 | PSL.BK, TTA.BK, INSET.BK, STGT.BK, SAT.BK, KGI.BK, CHG.BK, AAI.BK |
| 2023-03-31 | gate | 5 | 823,548 | 512,817 | 2,051 | PSL.BK, TTA.BK, SAT.BK, STGT.BK, AAI.BK |
| 2023-06-30 | top-quintile | 13 | 643,242 | 448,615 | 1,794 | PSL.BK, SPCG.BK, SAT.BK, TTW.BK, SMT.BK, TACC.BK, CHG.BK, AAI.BK |
| 2023-09-30 | top-quintile | 13 | 674,639 | 74,488 | 298 | PSL.BK, SPCG.BK, SAT.BK, TTW.BK, TACC.BK, TVO.BK, AAI.BK, PRM.BK |
| 2023-12-31 | top-quintile | 13 | 674,994 | 83,874 | 335 | PSL.BK, SPCG.BK, SMT.BK, SAT.BK, TACC.BK, TTW.BK, TVO.BK, PRM.BK |
| 2024-03-31 | top-quintile | 13 | 657,707 | 85,139 | 341 | SMT.BK, PSL.BK, SPCG.BK, TVO.BK, SAT.BK, TTW.BK, TEAM.BK, TACC.BK |
| 2024-06-30 | gate | 8 | 679,248 | 485,164 | 1,941 | SPCG.BK, NER.BK, SAT.BK, TTA.BK, PSL.BK, JAS.BK, STGT.BK, CREDIT.BK |
| 2024-09-30 | gate | 7 | 722,917 | 208,492 | 834 | SMT.BK, SPCG.BK, NER.BK, SAT.BK, TTA.BK, PSL.BK, JAS.BK |
| 2024-12-31 | gate | 10 | 583,806 | 176,187 | 705 | SMT.BK, SPCG.BK, NER.BK, SAT.BK, TTA.BK, PSL.BK, NEX.BK, JAS.BK |
| 2025-03-31 | gate | 11 | 526,485 | 115,602 | 462 | SMT.BK, SPCG.BK, NER.BK, SAT.BK, ROJNA.BK, TTA.BK, PSL.BK, NEX.BK |
| 2025-06-30 | gate | 10 | 516,684 | 232,117 | 928 | TEAM.BK, KGI.BK, ROJNA.BK, EPG.BK, SPCG.BK, TTA.BK, PSL.BK, SAT.BK |
| 2025-09-30 | gate | 5 | 614,152 | 322,242 | 1,289 | TEAM.BK, ROJNA.BK, SPCG.BK, PSL.BK, THANI.BK |
| 2025-12-31 | gate | 6 | 628,036 | 106,032 | 424 | TEAM.BK, ROJNA.BK, SPCG.BK, PSL.BK, THANI.BK, SMT.BK |
| 2026-03-31 | gate | 5 | 698,188 | 128,020 | 512 | TEAM.BK, ROJNA.BK, SPCG.BK, PSL.BK, THANI.BK |
| 2026-06-30 | top-quintile | 14 | 854,635 | 797,062 | 3,188 | TOA.BK, SIS.BK, TVO.BK, TTW.BK, BBIK.BK, SAT.BK, SISB.BK, SCCC.BK |
| 2026-09-30 | gate | 6 | 886,464 | 893,225 | 3,573 | MAJOR.BK, BAY.BK, ROJNA.BK, BLA.BK, TPIPL.BK, CREDIT.BK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
