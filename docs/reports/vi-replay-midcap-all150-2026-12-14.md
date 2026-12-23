# VI paper rule-faithful replay — 2026-12-14

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "TH"}`

## Result

- Portfolio: +6.7% total (4.2y, CAGR +1.6%, maxDD -34.0%, Sharpe~0.17)
- Benchmark (EW TH scored universe, gross): +17.1%
- Excess: -10.3pp
- Total costs paid: 19,708 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +0.94%
- Mean next-quarter return of universe (bench_3): +1.39%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 11 | 996,000 | 1,000,000 | 4,000 | PSL.BK, TTA.BK, SAT.BK, BCH.BK, STGT.BK, RCL.BK, ITC.BK, IRPC.BK |
| 2022-09-30 | gate | 11 | 894,655 | 132,370 | 529 | PSL.BK, TTA.BK, RCL.BK, STGT.BK, BCH.BK, ITC.BK, IRPC.BK, AAI.BK |
| 2022-12-31 | gate | 9 | 935,782 | 186,835 | 747 | PSL.BK, TTA.BK, RCL.BK, STGT.BK, ITC.BK, IRPC.BK, AAI.BK, BCP.BK |
| 2023-03-31 | gate | 11 | 886,304 | 162,011 | 648 | PSL.BK, TTA.BK, SAT.BK, RCL.BK, STGT.BK, ITC.BK, IRPC.BK, AAI.BK |
| 2023-06-30 | gate | 8 | 767,301 | 479,494 | 1,918 | BCP.BK, RCL.BK, PSL.BK, SPCG.BK, TTA.BK, IVL.BK, TOP.BK, NER.BK |
| 2023-09-30 | gate | 9 | 754,112 | 95,968 | 384 | BCP.BK, RCL.BK, PSL.BK, SPCG.BK, TTA.BK, IVL.BK, TFG.BK, TOP.BK |
| 2023-12-31 | gate | 8 | 803,417 | 95,517 | 382 | BCP.BK, RCL.BK, PSL.BK, SPCG.BK, TTA.BK, IVL.BK, TFG.BK, TOP.BK |
| 2024-03-31 | gate | 9 | 770,370 | 98,715 | 395 | BCP.BK, RCL.BK, PSL.BK, SPCG.BK, SAT.BK, TTA.BK, TFG.BK, IVL.BK |
| 2024-06-30 | gate | 15 | 788,139 | 421,635 | 1,687 | SPCG.BK, BCP.BK, NER.BK, SAT.BK, TOP.BK, TTA.BK, RCL.BK, PSL.BK |
| 2024-09-30 | gate | 13 | 841,905 | 254,075 | 1,016 | SMT.BK, SPCG.BK, PTTEP.BK, BCP.BK, NER.BK, SAT.BK, TOP.BK, TTA.BK |
| 2024-12-31 | gate | 16 | 717,873 | 144,888 | 580 | SMT.BK, SPCG.BK, PTTEP.BK, BCP.BK, NER.BK, SAT.BK, TOP.BK, TTA.BK |
| 2025-03-31 | gate | 20 | 664,754 | 170,797 | 683 | SMT.BK, SPCG.BK, PTTEP.BK, BCP.BK, NER.BK, SAT.BK, HANA.BK, TOP.BK |
| 2025-06-30 | gate | 20 | 656,916 | 355,700 | 1,423 | TEAM.BK, PTTEP.BK, KGI.BK, ROJNA.BK, AMATA.BK, EPG.BK, SPCG.BK, TTA.BK |
| 2025-09-30 | gate | 14 | 790,740 | 266,262 | 1,065 | TEAM.BK, PTTEP.BK, ROJNA.BK, AMATA.BK, SPCG.BK, PSL.BK, BCP.BK, SPRC.BK |
| 2025-12-31 | gate | 14 | 812,686 | 159,705 | 639 | TEAM.BK, PTTEP.BK, ROJNA.BK, AMATA.BK, SPCG.BK, PSL.BK, BCP.BK, TOP.BK |
| 2026-03-31 | gate | 13 | 923,766 | 173,683 | 695 | TEAM.BK, PTTEP.BK, ROJNA.BK, SPCG.BK, PSL.BK, BCP.BK, TOP.BK, AEONTS.BK |
| 2026-06-30 | gate | 13 | 1,006,768 | 501,923 | 2,008 | PTTEP.BK, RCL.BK, TOP.BK, SIRI.BK, SPALI.BK, MAJOR.BK, AEONTS.BK, SAWAD.BK |
| 2026-09-30 | gate | 13 | 1,067,389 | 227,483 | 910 | RCL.BK, SIRI.BK, SPALI.BK, MAJOR.BK, AEONTS.BK, BAY.BK, SAWAD.BK, BBL.BK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
