---
sym: BDMS.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BDMS.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Healthcare` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Healthcare (scorecard)  ⚠ inverted
- Industry: Medical Care Facilities
- Region guess: TH
- Business: Bangkok Dusit Medical Services Public Company Limited, together with its subsidiaries, operates hospitals in Thailand and internationally. It operates through two segments Hospital Operations; and Other Businesses That Support Hospital Business. The company operates hospitals under the Bangkok Hospital Group, Samitivej Hospital Group, BNH Hospital, Phyathai Hospital Group, Paolo Hospital, and...
- Name: Bangkok Dusit Medical Services Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 81.0 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 20.90 |
| intrinsic value | 9.46 |
| FCF yield | 3.62% |
| P/E | 21.3 |
| ROE | 14.97% |
| ROIC | 12.92% |
| net debt/EBITDA | 0.4 |
| interest coverage | 56.5 |
| insider % | 35.34% |
| div yield | 3.59% |
| payout | 76.34% |
| subscores | profitability=19.9 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=7.0 / owner_alignment=10.0 / valuation_mos=9.1 |

Note: alternate scorecard run scores this name 67.0 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 4.64% | run-1 |
| FCF yield | 3.62% | run-2 |
| P/B | 3.25 | run-1 |
| P/E (ttm) | 21.3 | run-2 |
| div yield (ttm) | 3.59% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.07 | vi-flags |
| vs 52w range | 92% of range (lo 16.71 / hi 21.20, last 20.85) | bars |
| 6m momentum (adj) | 17.20% | bars |
| vs sma200 | above | bars |
| mkt cap | 332.14B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
