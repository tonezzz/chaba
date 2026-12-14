---
sym: MINT.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — MINT.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Lodging
- Region guess: TH
- Business: Minor International Public Company Limited, together with its subsidiaries, operates as a hospitality, restaurant, and lifestyle company in Thailand, Australia, New Zealand, Europe, Latin America, Maldives, the Middle East, the People's Republic of China, and internationally. The company operates through three segments: Hotel, Mixed use and others, and Restaurant. The company operates hotels...
- Name: Minor International Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 72.9 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 23.35 |
| intrinsic value | 52.78 |
| FCF yield | 18.08% |
| P/E | 16.0 |
| ROE | 10.09% |
| ROIC | 4.99% |
| net debt/EBITDA | 4.5 |
| interest coverage | 1.8 |
| insider % | 53.64% |
| div yield | 3.00% |
| payout | 49.78% |
| subscores | profitability=14.1 / earnings_consistency=15.0 / balance_sheet=9.2 / moat_proxies=7.5 / owner_alignment=10.0 / valuation_mos=17.1 |

Note: alternate scorecard run scores this name 60.3 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.63% | run-1 |
| FCF yield | 18.08% | run-2 |
| P/B | 2.18 | run-1 |
| P/E (ttm) | 16.0 | run-2 |
| div yield (ttm) | 3.00% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=8.66 | vi-flags |
| vs 52w range | 58% of range (lo 19.84 / hi 25.89, last 23.35) | bars |
| 6m momentum (adj) | 6.59% | bars |
| vs sma200 | above | bars |
| mkt cap | 131.33B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
