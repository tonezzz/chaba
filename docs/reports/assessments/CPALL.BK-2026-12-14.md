---
sym: CPALL.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — CPALL.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (scorecard)
- Industry: Grocery Stores
- Region guess: TH
- Business: CP ALL Public Company Limited, together with its subsidiaries, operates convenience stores under the 7-Eleven name to other retailers primarily in Thailand, Malaysia, and internationally. The company operates through four segments: Convenience stores, Wholesale, Retail and Mall, and Other. It also operates frozen food plants and bakeries; distributes various commercial cards and tickets, and...
- Name: CP ALL Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 78.7 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 51.00 |
| intrinsic value | 65.48 |
| FCF yield | 10.27% |
| P/E | 15.4 |
| ROE | 20.42% |
| ROIC | 7.51% |
| net debt/EBITDA | 4.3 |
| interest coverage | 3.5 |
| insider % | 44.01% |
| div yield | 3.24% |
| payout | 49.79% |
| subscores | profitability=18.2 / earnings_consistency=15.0 / balance_sheet=11.3 / moat_proxies=7.0 / owner_alignment=10.0 / valuation_mos=17.2 |

Note: alternate scorecard run scores this name 65.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `accruals_gap` [medium] — NI rose while OCF flat/declined for 2+ consecutive years — earnings quality watch
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.28% | run-1 |
| FCF yield | 10.27% | run-2 |
| P/B | 3.30 | run-1 |
| P/E (ttm) | 15.4 | run-2 |
| div yield (ttm) | 3.24% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=5.60 | vi-flags |
| vs 52w range | 90% of range (lo 39.51 / hi 52.52, last 51.25) | bars |
| 6m momentum (adj) | 12.64% | bars |
| vs sma200 | above | bars |
| mkt cap | 454.47B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
