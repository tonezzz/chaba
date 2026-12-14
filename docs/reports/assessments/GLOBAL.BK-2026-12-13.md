---
sym: GLOBAL.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — GLOBAL.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Home Improvement Retail
- Region guess: TH
- Business: Siam Global House Public Company Limited engages in the merchandising of construction materials, home decorative products, and tools and equipment used in construction, home improvement, and household and gardening decoration in Thailand, Cambodia, and Myanmar. The company sells various products comprising electric appliances; doors and windows; home improvement and repair equipment; water...
- Name: Siam Global House Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 75.3 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 7.22 |
| intrinsic value | 10.57 |
| FCF yield | 11.72% |
| P/E | 14.7 |
| ROE | 7.69% |
| ROIC | 4.70% |
| net debt/EBITDA | 2.6 |
| interest coverage | 9.2 |
| insider % | 72.09% |
| div yield | 2.55% |
| payout | 37.66% |
| subscores | profitability=12.7 / earnings_consistency=15.0 / balance_sheet=14.5 / moat_proxies=5.7 / owner_alignment=10.0 / valuation_mos=17.4 |

Note: alternate scorecard run scores this name 69.0 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.78% | run-1 |
| FCF yield | 11.72% | run-2 |
| P/B | 1.52 | run-1 |
| P/E (ttm) | 14.7 | run-2 |
| div yield (ttm) | 2.55% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=3.71 | vi-flags |
| vs 52w range | 70% of range (lo 5.40 / hi 8.00, last 7.22) | bars |
| 6m momentum (adj) | 14.60% | bars |
| vs sma200 | above | bars |
| mkt cap | 40.45B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
