---
sym: CENTEL.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — CENTEL.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Resorts & Casinos
- Region guess: TH
- Business: Central Plaza Hotel Public Company Limited, together with its subsidiaries, engages in the hotel business in Thailand, the Republic of Maldives, and Japan. It operates in two segments, Hotel and Related Services Operation; and Food and Ice-Cream. It is also involved in the food and beverage, hotel management, import and export, and labour contracting businesses, as well as operates learning...
- Name: Central Plaza Hotel Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 65.5 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 44.60 |
| intrinsic value | 31.99 |
| FCF yield | 5.74% |
| P/E | 16.3 |
| ROE | 8.89% |
| ROIC | 3.01% |
| net debt/EBITDA | 5.1 |
| interest coverage | 1.8 |
| insider % | 58.31% |
| div yield | 1.50% |
| payout | 24.52% |
| subscores | profitability=12.0 / earnings_consistency=15.0 / balance_sheet=7.4 / moat_proxies=7.5 / owner_alignment=10.0 / valuation_mos=13.6 |

Note: alternate scorecard run scores this name 50.0 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 2.76% | run-1 |
| FCF yield | 5.74% | run-2 |
| P/B | 2.44 | run-1 |
| P/E (ttm) | 16.3 | run-2 |
| div yield (ttm) | 1.50% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=4.13 | vi-flags |
| vs 52w range | 83% of range (lo 29.09 / hi 48.00, last 44.80) | bars |
| 6m momentum (adj) | 33.73% | bars |
| vs sma200 | above | bars |
| mkt cap | 60.21B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
