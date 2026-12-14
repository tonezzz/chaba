---
sym: CRC.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — CRC.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Department Stores
- Region guess: TH
- Business: Central Retail Corporation Public Company Limited operates as a multi-format retailing business in Thailand, Italy, Vietnam, and internationally. It operates through three segments: Fashion, Food Products, and Hardline. The company is involved in investing; retail; service; trademark services; pet food and gadgets retail and services; supermarkets; E-commerce; outerwear manufacturing;...
- Name: Central Retail Corporation Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 66.5 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 29.00 |
| intrinsic value | 44.08 |
| FCF yield | 12.16% |
| P/E | 19.7 |
| ROE | 11.32% |
| ROIC | -4.99% |
| net debt/EBITDA | 13.4 |
| interest coverage | -2.8 |
| insider % | 59.26% |
| div yield | 1.83% |
| payout | 34.47% |
| subscores | profitability=12.0 / earnings_consistency=15.0 / balance_sheet=7.0 / moat_proxies=6.4 / owner_alignment=10.0 / valuation_mos=16.1 |

Note: alternate scorecard run scores this name 56.1 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=high
- Fired:
  - `earnings_volatility` [high] — NI max/min = 137.0x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 4.49% | run-1 |
| FCF yield | 12.16% | run-2 |
| P/B | 2.52 | run-1 |
| P/E (ttm) | 19.7 | run-2 |
| div yield (ttm) | 1.83% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.82 | vi-flags |
| vs 52w range | 75% of range (lo 15.75 / hi 33.50, last 29.00) | bars |
| 6m momentum (adj) | 38.76% | bars |
| vs sma200 | above | bars |
| mkt cap | 174.90B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
