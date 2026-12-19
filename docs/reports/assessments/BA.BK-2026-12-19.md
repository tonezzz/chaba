---
sym: BA.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BA.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Airlines
- Region guess: TH
- Business: Bangkok Airways Public Company Limited, together with its subsidiaries, provides air transportation and airport services. The company operates through Airline, Airport, and Supporting Airline Business segments. The Airline segment engages in the sale of tickets, as well as the provision of services for passengers. The Airport segment offers location services for passengers and airlines. The...
- Name: Bangkok Airways Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`vi-score-incremental-2026-12-19.json`, 2026-12-19)

| field | value |
|---|---|
| score | 71.4 |
| gate | False (scorecard vi-score-incremental-2026-12-19.json) |
| mos_flag | False |
| price | 18.75 |
| intrinsic value | 18.65 |
| FCF yield | 13.00% |
| P/E | 9.3 |
| ROE | 26.84% |
| ROIC | 12.86% |
| net debt/EBITDA | 2.1 |
| interest coverage | 3.0 |
| insider % | 68.32% |
| div yield | 6.58% |
| payout | — |
| subscores | profitability=78.2 / earnings_consistency=70.5 / balance_sheet=75.0 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=78.9 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (2/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- score_sanity: clean — bounds/plausibility/drift checks all pass (or name not in a committed scorecard)
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 10.77% | 1/P-E (run-2) |
| FCF yield | 13.00% | run-2 |
| P/B | — | — |
| P/E (ttm) | 9.3 | run-2 |
| div yield (ttm) | 6.58% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.58 | vi-flags |
| vs 52w range | 83% of range (lo 12.44 / hi 20.00, last 18.75) | bars |
| 6m momentum (adj) | 14.86% | bars |
| vs sma200 | above | bars |
| mkt cap | 38.89B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
