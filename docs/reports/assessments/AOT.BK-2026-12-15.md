---
sym: AOT.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — AOT.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Airports & Air Services
- Region guess: TH
- Business: Airports of Thailand Public Company Limited, together with its subsidiaries, engages in the airport business in Thailand. The company engages in airport management, hotel business, ground service business, security business, and management of perishable goods projects. It operates six international airports, including Suvarnabhumi Airport, Don Mueang International Airport, Chiang Mai...
- Name: Airports of Thailand Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 49.3 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 52.25 |
| intrinsic value | 29.93 |
| FCF yield | 4.58% |
| P/E | 38.7 |
| ROE | — |
| ROIC | — |
| net debt/EBITDA | 0.0 |
| interest coverage | — |
| insider % | 72.96% |
| div yield | 1.55% |
| payout | 60.00% |
| subscores | profitability=5.7 / earnings_consistency=12.0 / balance_sheet=12.2 / moat_proxies=2.5 / owner_alignment=10.0 / valuation_mos=6.9 |
| data gaps | no ROE (missing NI/equity), no ROIC |

Note: alternate scorecard run scores this name 58.3 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/4y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 2.06% | run-1 |
| FCF yield | 4.58% | run-2 |
| P/B | 10.77 | run-1 |
| P/E (ttm) | 38.7 | run-2 |
| div yield (ttm) | 1.55% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.41 | vi-flags |
| vs 52w range | 49% of range (lo 42.22 / hi 66.02, last 54.00) | bars |
| 6m momentum (adj) | -3.01% | bars |
| vs sma200 | below | bars |
| mkt cap | 746.43B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
