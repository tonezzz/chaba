---
sym: RCL.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — RCL.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Marine Shipping
- Region guess: TH
- Business: Regional Container Lines Public Company Limited, together with its subsidiaries, engages in the feeder and vessel operations in Thailand, Singapore, Hong Kong, the People's Republic of China, Taiwan, and internationally. It also provides sea freight services for oversized cargo and dangerous goods; and logistics solutions comprising ocean freight/air freight/cross border, inland haulage,...
- Name: Regional Container Lines Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 78.7 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 38.50 |
| intrinsic value | 31.35 |
| FCF yield | 6.51% |
| P/E | 3.7 |
| ROE | 15.32% |
| ROIC | 9.81% |
| net debt/EBITDA | 0.7 |
| interest coverage | 9.5 |
| insider % | 57.05% |
| div yield | 6.49% |
| payout | 23.79% |
| subscores | profitability=16.9 / earnings_consistency=15.0 / balance_sheet=16.5 / moat_proxies=2.5 / owner_alignment=10.0 / valuation_mos=17.8 |
| data gaps | no gross margin |

Note: alternate scorecard run scores this name 74.3 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=2  worst_severity=high
- Fired:
  - `div_coverage` [high] — FCF/dividends = -0.96 (annual-3y) (<1.0) — payout exceeds cash generation (BANPU trap)
  - `earnings_volatility` [high] — NI max/min = 16.4x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 19.68% | run-1 |
| FCF yield | 6.51% | run-2 |
| P/B | 0.51 | run-1 |
| P/E (ttm) | 3.7 | run-2 |
| div yield (ttm) | 6.49% | run-2 |
| div coverage (FCF/div) | FIRED (high) — FCF/div=-0.96 | vi-flags |
| vs 52w range | 57% of range (lo 23.69 / hi 49.60, last 38.50) | bars |
| 6m momentum (adj) | 22.30% | bars |
| vs sma200 | above | bars |
| mkt cap | 31.91B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
