# VI paper rule-faithful replay — 2026-12-13

Card OPS-2308. Replays the LIVE selection rule (absolute Phase-0 score>=60 & price<=0.77*IV; all gate-passers when >=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over the vi-backtest PIT obs (survivorship-biased universe).

**Variant opts:** `{"cap_n": null, "force_quintile": false, "gate_score": 60.0, "mos": true, "neutral_comp": null, "neutral_owner": false, "region": "TH"}`

## Result

- Portfolio: +46.1% total (4.2y, CAGR +9.4%, maxDD -12.8%, Sharpe~0.63)
- Benchmark (EW TH scored universe, gross): +26.4%
- Excess: +19.7pp
- Total costs paid: 25,131 THB
- Holdings marked at 0 (no fwd_3): 0

## Attribution

- Mean next-quarter return of selected names: +2.70%
- Mean next-quarter return of universe (bench_3): +1.84%

## Reading

Net of 0.4% RT costs the book's result vs the equal-weight scored universe of the SAME region is the headline number — read the sign, not just the magnitude. Benchmark is the obs-universe mean (region-correct; the backtest's bench_* fields pool TH+US and are NOT used). Survivorship bias flatters both legs equally, so the RELATIVE verdict is the robust part; absolute returns are overstated on both sides.

## Per-quarter

| date | rule | n | NAV | turnover | cost | names |
|---|---|---|---|---|---|---|
| 2022-06-30 | gate | 6 | 996,000 | 1,000,000 | 4,000 | BCH.BK, RCL.BK, ITC.BK, IRPC.BK, BCP.BK, PTTGC.BK |
| 2022-09-30 | gate | 6 | 928,054 | 27,279 | 109 | RCL.BK, BCH.BK, ITC.BK, IRPC.BK, BCP.BK, PTTGC.BK |
| 2022-12-31 | gate | 5 | 995,206 | 178,159 | 713 | RCL.BK, ITC.BK, IRPC.BK, BCP.BK, PTTGC.BK |
| 2023-03-31 | gate | 6 | 950,280 | 159,199 | 637 | RCL.BK, ITC.BK, IRPC.BK, PTT.BK, BCP.BK, PTTGC.BK |
| 2023-06-30 | top-quintile | 16 | 888,807 | 669,250 | 2,677 | BCP.BK, SPRC.BK, RCL.BK, SPALI.BK, PTTEP.BK, BCH.BK, BTG.BK, TASCO.BK |
| 2023-09-30 | gate | 5 | 902,690 | 636,521 | 2,546 | BCP.BK, RCL.BK, IVL.BK, TFG.BK, TOP.BK |
| 2023-12-31 | gate | 5 | 962,364 | 26,888 | 108 | BCP.BK, RCL.BK, IVL.BK, TFG.BK, TOP.BK |
| 2024-03-31 | gate | 5 | 935,848 | 74,583 | 298 | BCP.BK, RCL.BK, TFG.BK, IVL.BK, TOP.BK |
| 2024-06-30 | gate | 7 | 998,696 | 572,290 | 2,289 | BCP.BK, TOP.BK, RCL.BK, SIRI.BK, KBANK.BK, BBL.BK, THAI.BK |
| 2024-09-30 | gate | 6 | 1,071,373 | 339,865 | 1,359 | PTTEP.BK, BCP.BK, TOP.BK, RCL.BK, SIRI.BK, THAI.BK |
| 2024-12-31 | gate | 6 | 970,045 | 64,525 | 258 | PTTEP.BK, BCP.BK, TOP.BK, RCL.BK, SIRI.BK, THAI.BK |
| 2025-03-31 | gate | 9 | 937,258 | 313,095 | 1,252 | PTTEP.BK, BCP.BK, HANA.BK, TOP.BK, RCL.BK, SIRI.BK, BAM.BK, SAWAD.BK |
| 2025-06-30 | gate | 10 | 934,077 | 597,584 | 2,390 | PTTEP.BK, AMATA.BK, BCP.BK, SPRC.BK, TOP.BK, EGCO.BK, SAWAD.BK, BBL.BK |
| 2025-09-30 | gate | 9 | 1,138,458 | 174,497 | 698 | PTTEP.BK, AMATA.BK, BCP.BK, SPRC.BK, TOP.BK, EGCO.BK, BBL.BK, AAV.BK |
| 2025-12-31 | gate | 8 | 1,173,077 | 302,731 | 1,211 | PTTEP.BK, AMATA.BK, BCP.BK, TOP.BK, EGCO.BK, SAWAD.BK, BBL.BK, AAV.BK |
| 2026-03-31 | gate | 8 | 1,355,307 | 289,792 | 1,159 | PTTEP.BK, BCP.BK, TOP.BK, AEONTS.BK, EGCO.BK, SAWAD.BK, BBL.BK, AAV.BK |
| 2026-06-30 | gate | 9 | 1,362,437 | 466,831 | 1,867 | PTTEP.BK, RCL.BK, TOP.BK, SIRI.BK, SPALI.BK, AEONTS.BK, SAWAD.BK, BBL.BK |
| 2026-09-30 | gate | 7 | 1,461,129 | 389,756 | 1,559 | RCL.BK, SIRI.BK, SPALI.BK, AEONTS.BK, SAWAD.BK, BBL.BK, AAV.BK |

## Caveats

- Survivorship-biased universe (today's liquid names).
- obs = names meeting the backtest rank-score minimum — sparse names absent (selection bias vs live top-80).
- Owner component uses CURRENT insider%/5y-div snapshots held constant (only source; sticky fields) — unless --neutral-owner was run.
- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).
- ni_years/fcf_years approximated by panel depth n_fy; trailing_pe uses latest-FY NI basis not quoteSummary TTM.
- Final quarter-end rebalance cost is charged with no subsequent return period (conservative by ~0.16%).
- Sensitivity: --neutral-owner (insider%=0) run gives +58.5% vs +46.1% — the current-snapshot insider field is a mild headwind here, verdict unchanged.
