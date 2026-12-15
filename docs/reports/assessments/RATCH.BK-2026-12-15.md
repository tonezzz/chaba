---
sym: RATCH.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — RATCH.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Utilities` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Utilities (sector-decay supplement)  ⚠ inverted
- Industry: Utilities - Independent Power Producers
- Region guess: TH
- Business: Ratch Group Public Company Limited, an energy and infrastructure company, engages in the generation and sales of electricity and steam in Thailand, Australia, Singapore, Indonesia, and internationally. The company operates through four segments: Domestic Electricity Generating, Domestic Renewable Energy, International Power Projects, and Domestic Related Business and Infrastructure. It...
- Name: Ratch Group Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 59.4 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 35.50 |
| intrinsic value | 29.82 |
| FCF yield | 10.65% |
| P/E | 14.0 |
| ROE | 6.66% |
| ROIC | 0.80% |
| net debt/EBITDA | 6.5 |
| interest coverage | 0.5 |
| insider % | — |
| div yield | 3.94% |
| payout | — |
| subscores | profitability=24.1 / earnings_consistency=94.0 / balance_sheet=37.4 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=93.4 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `leverage_trend` [medium] — net debt rising 4y while interest coverage 2.7x (<3)
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 7.56% | run-1 |
| FCF yield | 10.65% | run-1 |
| P/B | 0.74 | run-1 |
| P/E (ttm) | 14.0 | run-1 |
| div yield (ttm) | 3.94% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=2.36 | vi-flags |
| vs 52w range | 71% of range (lo 26.97 / hi 39.25, last 35.70) | bars |
| 6m momentum (adj) | 23.27% | bars |
| vs sma200 | above | bars |
| mkt cap | 77.21B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
