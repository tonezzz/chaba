---
sym: SIRI.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — SIRI.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (sector-decay supplement)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Sansiri Public Company Limited, together with its subsidiaries, engages in the property development business in Thailand. The company operates through three segments: Property Development Business; Building Management, Project Management, and Real Estate Brokerage Business; and Hotel Business. It develops single houses, townhomes, home offices, and condominium projects. The company also offers...
- Name: Sansiri Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 62.3 |
| gate | True (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | True |
| price | 1.43 |
| intrinsic value | 3.33 |
| FCF yield | 27.78% |
| P/E | 5.7 |
| ROE | 9.12% |
| ROIC | 2.54% |
| net debt/EBITDA | 11.4 |
| interest coverage | 8.5 |
| insider % | — |
| div yield | 9.09% |
| payout | — |
| subscores | profitability=33.1 / earnings_consistency=94.0 / balance_sheet=42.5 / moat_proxies=32.5 / owner_alignment=82.0 / valuation=100.0 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI max/min = 3.0x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 20.99% | run-1 |
| FCF yield | 27.78% | run-1 |
| P/B | 0.55 | run-1 |
| P/E (ttm) | 5.7 | run-1 |
| div yield (ttm) | 9.09% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=2.47 | vi-flags |
| vs 52w range | 80% of range (lo 1.19 / hi 1.49, last 1.43) | bars |
| 6m momentum (adj) | 4.87% | bars |
| vs sma200 | above | bars |
| mkt cap | 25.14B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
