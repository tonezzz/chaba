---
sym: GPSC.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — GPSC.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Utilities` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Utilities (scorecard)  ⚠ inverted
- Industry: Utilities - Regulated Electric
- Region guess: TH
- Business: Global Power Synergy Public Company Limited, together with its subsidiaries, engages in the production and distribution of electricity, steam, and water for industrial use to the government and industrial customers in Thailand. It operates through three segments: Independent Power Producer, Small Power Producer, and Others. The company generates electricity through solar, wind, hydropower, and...
- Name: Global Power Synergy Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 66.8 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 49.70 |
| intrinsic value | 83.35 |
| FCF yield | 13.42% |
| P/E | 14.2 |
| ROE | 6.13% |
| ROIC | 3.17% |
| net debt/EBITDA | 6.2 |
| interest coverage | 2.3 |
| insider % | 79.49% |
| div yield | 3.02% |
| payout | 64.16% |
| subscores | profitability=10.3 / earnings_consistency=15.0 / balance_sheet=8.0 / moat_proxies=6.0 / owner_alignment=10.0 / valuation_mos=17.5 |

Note: alternate scorecard run scores this name 59.4 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=2  worst_severity=high
- Fired:
  - `accruals_gap` [medium] — NI rose while OCF flat/declined for 2+ consecutive years — earnings quality watch
  - `earnings_volatility` [high] — NI max/min = 8.2x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 3.37% | run-1 |
| FCF yield | 13.42% | run-2 |
| P/B | 1.33 | run-1 |
| P/E (ttm) | 14.2 | run-2 |
| div yield (ttm) | 3.02% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=7.87 | vi-flags |
| vs 52w range | 81% of range (lo 29.67 / hi 54.25, last 49.70) | bars |
| 6m momentum (adj) | 24.07% | bars |
| vs sma200 | above | bars |
| mkt cap | 140.14B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
