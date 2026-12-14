---
sym: HMPRO.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — HMPRO.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Home Improvement Retail
- Region guess: TH
- Business: Home Product Center Public Company Limited, together with its subsidiaries, operates as a home improvement retailer in Thailand, Malaysia, and Vietnam. It engages in the trading of various goods and materials for construction, addition, refurbishment, and renovation, as well as improvement of buildings, houses, and residential places, including appliances, small appliances, storages and...
- Name: Home Product Center Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 83.4 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 6.40 |
| intrinsic value | 5.12 |
| FCF yield | 6.40% |
| P/E | 14.2 |
| ROE | 23.03% |
| ROIC | 12.87% |
| net debt/EBITDA | 1.8 |
| interest coverage | 11.4 |
| insider % | 67.57% |
| div yield | 5.94% |
| payout | 84.44% |
| subscores | profitability=20.0 / earnings_consistency=15.0 / balance_sheet=17.2 / moat_proxies=6.1 / owner_alignment=10.0 / valuation_mos=15.1 |

Note: alternate scorecard run scores this name 72.9 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `wc_drift` [medium] — receivables+inventory growing >1.3x revenue for 2+ consecutive years
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 7.66% | run-1 |
| FCF yield | 6.40% | run-2 |
| P/B | 3.30 | run-1 |
| P/E (ttm) | 14.2 | run-2 |
| div yield (ttm) | 5.94% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.03 | vi-flags |
| vs 52w range | 57% of range (lo 5.60 / hi 7.06, last 6.44) | bars |
| 6m momentum (adj) | 10.97% | bars |
| vs sma200 | above | bars |
| mkt cap | 82.48B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
