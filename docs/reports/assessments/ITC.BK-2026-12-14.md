---
sym: ITC.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — ITC.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (scorecard)
- Industry: Packaged Foods
- Region guess: TH
- Business: i-Tail Corporation Public Company Limited, together with its subsidiaries, manufactures, imports, and distributes pet food products in Thailand, Asia, Oceania, the United States, Europe, and internationally. It operates in two segments: Pet Food and Other Businesses. The company offers wet and dry food products for cats and dogs; dog and cat treats; kidney-friendly cat and dog foods; and wet...
- Name: i-Tail Corporation Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 79.0 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 18.15 |
| intrinsic value | 8.12 |
| FCF yield | 3.58% |
| P/E | 16.7 |
| ROE | 12.50% |
| ROIC | 11.51% |
| net debt/EBITDA | -2.0 |
| interest coverage | 260.1 |
| insider % | 81.58% |
| div yield | 6.06% |
| payout | 92.59% |
| subscores | profitability=18.5 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=8.2 / owner_alignment=7.0 / valuation_mos=10.3 |

Note: alternate scorecard run scores this name 66.6 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `div_coverage` [medium] — FCF/dividends = 0.87 (annual-3y) (<1.0) — payout exceeds cash generation (BANPU trap)
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.42% | run-1 |
| FCF yield | 3.58% | run-2 |
| P/B | 2.37 | run-1 |
| P/E (ttm) | 16.7 | run-2 |
| div yield (ttm) | 6.06% | run-2 |
| div coverage (FCF/div) | FIRED (medium) — FCF/div=0.87 | vi-flags |
| vs 52w range | 98% of range (lo 13.46 / hi 18.15, last 18.05) | bars |
| 6m momentum (adj) | 15.04% | bars |
| vs sma200 | above | bars |
| mkt cap | 54.45B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
