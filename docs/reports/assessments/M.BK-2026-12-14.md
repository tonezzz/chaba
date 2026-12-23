---
sym: M.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — M.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Restaurants
- Region guess: TH
- Business: MK Restaurant Group Public Company Limited, together with its subsidiaries, engages in the sale of food and beverages through restaurants under the MK Restaurants trademark in Thailand. The company operates through the Restaurant Business and Other Businesses segments. It also provides training services; and manufactures and distributes food products. The company was formerly known as MK...
- Name: MK Restaurant Group Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 76.4 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 20.50 |
| intrinsic value | 24.59 |
| FCF yield | 9.60% |
| P/E | 25.9 |
| ROE | 6.49% |
| ROIC | 3.72% |
| net debt/EBITDA | 0.9 |
| interest coverage | 8.1 |
| insider % | 72.50% |
| div yield | 4.39% |
| payout | 114.31% |
| subscores | profitability=11.4 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=8.6 / owner_alignment=7.0 / valuation_mos=14.4 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 3.85% | 1/P-E (run-2) |
| FCF yield | 9.60% | run-2 |
| P/B | — | — |
| P/E (ttm) | 25.9 | run-2 |
| div yield (ttm) | 4.39% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 60% of range (lo 16.35 / hi 23.23, last 20.45) | bars |
| 6m momentum (adj) | 0.65% | bars |
| vs sma200 | above | bars |
| mkt cap | 18.48B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
