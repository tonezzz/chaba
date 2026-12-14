---
sym: DELTA.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — DELTA.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Electrical Equipment & Parts
- Region guess: TH
- Business: Delta Electronics (Thailand) Public Company Limited, together with its subsidiaries, researches and develops, manufactures, and distributes electronic products. The company operates through four segments: Power Electronics, Mobility, Infrastructure, and Automation. It offers inductors, RF inductors, transformers, networking products, EMI filters, solenoids, current sensing resistors, and power...
- Name: Delta Electronics (Thailand) Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 72.8 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 169.00 |
| intrinsic value | 13.12 |
| FCF yield | 0.62% |
| P/E | 69.8 |
| ROE | 25.65% |
| ROIC | 25.96% |
| net debt/EBITDA | -0.5 |
| interest coverage | 423.3 |
| insider % | 63.10% |
| div yield | 0.36% |
| payout | 24.79% |
| subscores | profitability=19.9 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=7.0 / owner_alignment=10.0 / valuation_mos=0.9 |

Note: alternate scorecard run scores this name 65.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI max/min = 3.7x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 0.98% | run-1 |
| FCF yield | 0.62% | run-2 |
| P/B | 18.63 | run-1 |
| P/E (ttm) | 69.8 | run-2 |
| div yield (ttm) | 0.36% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.91 | vi-flags |
| vs 52w range | 6% of range (lo 159.14 / hi 364.00, last 171.50) | bars |
| 6m momentum (adj) | -52.88% | bars |
| vs sma200 | below | bars |
| mkt cap | 2,108.07B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
