---
sym: SCC.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — SCC.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Conglomerates
- Region guess: TH
- Business: The Siam Cement Public Company Limited, together with its subsidiaries, operates in the cement and building materials, chemicals, and packaging businesses in Thailand and internationally. It operates through SCG Cement and Green Solutions; SCG Smart Living and SCG Distribution and Retail; SCG Decor; SCG Chemicals; SCGP; and Other segments. The SCG Cement and Green Solutions segment produces...
- Name: The Siam Cement Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 57.1 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 233.00 |
| intrinsic value | 200.77 |
| FCF yield | 6.89% |
| P/E | 17.0 |
| ROE | 4.17% |
| ROIC | -0.91% |
| net debt/EBITDA | 11.7 |
| interest coverage | -0.7 |
| insider % | 45.87% |
| div yield | 3.00% |
| payout | 43.76% |
| subscores | profitability=7.6 / earnings_consistency=15.0 / balance_sheet=5.2 / moat_proxies=4.2 / owner_alignment=10.0 / valuation_mos=15.1 |

Note: alternate scorecard run scores this name 49.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=high
- Fired:
  - `earnings_volatility` [high] — NI max/min = 7.4x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.52% | run-1 |
| FCF yield | 6.89% | run-2 |
| P/B | 0.77 | run-1 |
| P/E (ttm) | 17.0 | run-2 |
| div yield (ttm) | 3.00% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=3.63 | vi-flags |
| vs 52w range | 65% of range (lo 162.31 / hi 278.00, last 237.00) | bars |
| 6m momentum (adj) | 3.08% | bars |
| vs sma200 | above | bars |
| mkt cap | 279.60B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
