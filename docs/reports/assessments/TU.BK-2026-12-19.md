---
sym: TU.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — TU.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (scorecard)
- Industry: Packaged Foods
- Region guess: TH
- Business: Thai Union Group Public Company Limited, together with its subsidiaries, manufactures and sells frozen, chilled, and canned seafood in Thailand and internationally. The company operates through four segments: Ambient Seafood; Frozen and Chilled Seafood and Related Businesses; Pet food; and Value-Added and Other Businesses. It provides ambient seafood products, including tuna, sardines,...
- Name: Thai Union Group Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`vi-score-incremental-2026-12-19.json`, 2026-12-19)

| field | value |
|---|---|
| score | 62.2 |
| gate | False (scorecard vi-score-incremental-2026-12-19.json) |
| mos_flag | False |
| price | 14.00 |
| intrinsic value | 17.39 |
| FCF yield | 11.18% |
| P/E | 11.6 |
| ROE | 10.31% |
| ROIC | 4.53% |
| net debt/EBITDA | 5.6 |
| interest coverage | 3.2 |
| insider % | 36.55% |
| div yield | 5.84% |
| payout | — |
| subscores | profitability=39.7 / earnings_consistency=70.5 / balance_sheet=51.2 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=95.3 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- score_sanity: clean — bounds/plausibility/drift checks all pass (or name not in a committed scorecard)
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 8.64% | 1/P-E (run-2) |
| FCF yield | 11.18% | run-2 |
| P/B | — | — |
| P/E (ttm) | 11.6 | run-2 |
| div yield (ttm) | 5.84% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.99 | vi-flags |
| vs 52w range | 90% of range (lo 10.28 / hi 14.40, last 14.00) | bars |
| 6m momentum (adj) | 26.59% | bars |
| vs sma200 | above | bars |
| mkt cap | 53.97B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
