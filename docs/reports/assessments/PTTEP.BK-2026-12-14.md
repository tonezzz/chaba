---
sym: PTTEP.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — PTTEP.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Energy (scorecard)
- Industry: Oil & Gas E&P
- Region guess: TH
- Business: PTT Exploration and Production Public Company Limited, together with its subsidiaries, engages in the exploration, development, and production of petroleum in Thailand, rest of Southeast Asia, the Middle East, Africa, and internationally. It operates through Exploration and Production; and Other Businesses and Corporate segments. The company is also involved in the gas pipeline transportation...
- Name: PTT Exploration and Production Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 85.7 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 141.00 |
| intrinsic value | 92.64 |
| FCF yield | 5.26% |
| P/E | 7.9 |
| ROE | 11.61% |
| ROIC | 13.03% |
| net debt/EBITDA | 0.3 |
| interest coverage | 7.6 |
| insider % | 69.36% |
| div yield | 6.49% |
| payout | 50.98% |
| subscores | profitability=18.1 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=7.5 / owner_alignment=10.0 / valuation_mos=15.1 |

Note: alternate scorecard run scores this name 80.4 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 12.85% | run-1 |
| FCF yield | 5.26% | run-2 |
| P/B | 0.98 | run-1 |
| P/E (ttm) | 7.9 | run-2 |
| div yield (ttm) | 6.49% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.25 | vi-flags |
| vs 52w range | 62% of range (lo 98.40 / hi 166.50, last 140.50) | bars |
| 6m momentum (adj) | 0.23% | bars |
| vs sma200 | below | bars |
| mkt cap | 559.77B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
