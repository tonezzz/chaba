---
sym: PLANB.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — PLANB.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Communication Services` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Communication Services (scorecard)  ⚠ inverted
- Industry: Advertising Agencies
- Region guess: TH
- Business: Plan B Media Public Company Limited, together with its subsidiaries, provides advertising media production services in Thailand. The company operates in two segments, Out-of-Home Media and Engagement Marketing. The Out-of-Home Media segment offers advertising media production, advertising space, and airtime rental services. The Engagement Marketing segment provides sports marketing and artist...
- Name: Plan B Media Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 79.3 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 7.56 |
| intrinsic value | 9.13 |
| FCF yield | 9.66% |
| P/E | 29.1 |
| ROE | 9.44% |
| ROIC | 10.59% |
| net debt/EBITDA | 0.4 |
| interest coverage | 8.2 |
| insider % | 79.27% |
| div yield | 1.15% |
| payout | 98.29% |
| subscores | profitability=17.0 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=6.7 / owner_alignment=7.0 / valuation_mos=13.6 |

Note: alternate scorecard run scores this name 67.4 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=high
- Fired:
  - `earnings_volatility` [high] — NI max/min = 17.3x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 2.94% | run-1 |
| FCF yield | 9.66% | run-2 |
| P/B | 2.86 | run-1 |
| P/E (ttm) | 29.1 | run-2 |
| div yield (ttm) | 1.15% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=4.32 | vi-flags |
| vs 52w range | 78% of range (lo 3.05 / hi 9.05, last 7.70) | bars |
| 6m momentum (adj) | 92.79% | bars |
| vs sma200 | above | bars |
| mkt cap | 34.78B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
