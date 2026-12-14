---
sym: ADVANC.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — ADVANC.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Communication Services` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Communication Services (scorecard)  ⚠ inverted
- Industry: Telecom Services
- Region guess: TH
- Business: Advanced Info Service Public Company Limited operates as a telecommunications company primarily in Thailand. The company operates through three segments: Mobile Phone Services, Mobile Phone and Equipment Sales, and Datanet and Broadband Services. The company offers post and prepaid services; and on top and roaming services; digital marketing services; and cloud and it solutions; cloud & data...
- Name: Advanced Info Service Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 83.9 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 328.00 |
| intrinsic value | 309.64 |
| FCF yield | 7.55% |
| P/E | 17.7 |
| ROE | 44.68% |
| ROIC | 17.44% |
| net debt/EBITDA | 1.4 |
| interest coverage | 8.1 |
| insider % | 69.94% |
| div yield | 5.30% |
| payout | 92.48% |
| subscores | profitability=19.8 / earnings_consistency=15.0 / balance_sheet=18.7 / moat_proxies=7.5 / owner_alignment=7.0 / valuation_mos=15.9 |

Note: alternate scorecard run scores this name 73.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 3.83% | run-1 |
| FCF yield | 7.55% | run-2 |
| P/B | 24.99 | run-1 |
| P/E (ttm) | 17.7 | run-2 |
| div yield (ttm) | 5.30% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.09 | vi-flags |
| vs 52w range | 59% of range (lo 276.75 / hi 375.03, last 335.00) | bars |
| 6m momentum (adj) | -4.45% | bars |
| vs sma200 | below | bars |
| mkt cap | 975.54B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
