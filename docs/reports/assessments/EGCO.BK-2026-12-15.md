---
sym: EGCO.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — EGCO.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Utilities` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Utilities (scorecard)  ⚠ inverted
- Industry: Utilities - Independent Power Producers
- Region guess: TH
- Business: Electricity Generating Public Company Limited, together with its subsidiaries, generates and sells electricity to government sector and industrial users primarily in Thailand, Laos, the Philippines, Indonesia, Australia, South Korea, Taiwan, and the United States. It operates through Electricity Generation and Other Businesses segments. The company generates electricity from various resources,...
- Name: Electricity Generating Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 54.3 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 133.00 |
| intrinsic value | 73.01 |
| FCF yield | 4.39% |
| P/E | 9.8 |
| ROE | 4.74% |
| ROIC | 0.83% |
| net debt/EBITDA | 17.4 |
| interest coverage | 0.4 |
| insider % | 63.59% |
| div yield | 4.89% |
| payout | 47.72% |
| subscores | profitability=4.2 / earnings_consistency=11.2 / balance_sheet=7.5 / moat_proxies=8.1 / owner_alignment=10.0 / valuation_mos=13.3 |

Note: alternate scorecard run scores this name 56.3 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 0.84% | run-1 |
| FCF yield | 4.39% | run-2 |
| P/B | 0.64 | run-1 |
| P/E (ttm) | 9.8 | run-2 |
| div yield (ttm) | 4.89% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.90 | vi-flags |
| vs 52w range | 92% of range (lo 104.74 / hi 136.00, last 133.50) | bars |
| 6m momentum (adj) | 19.51% | bars |
| vs sma200 | above | bars |
| mkt cap | 70.02B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
