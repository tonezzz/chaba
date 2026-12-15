---
sym: SCGP.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — SCGP.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Basic Materials (sector-decay supplement)
- Industry: Packaging & Containers
- Region guess: TH
- Business: SCG Packaging Public Company Limited provides consumer packaging solutions in Thailand, Vietnam, Indonesia, China, and internationally. It operates through Integrated Packaging Business, Fibrous Business, and Recycling Business and Corporate segments. The Integrated Packaging segment offers fiber packaging, such as corrugated containers; retail display packaging; packaging paper products,...
- Name: SCG Packaging Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 63.0 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 24.20 |
| intrinsic value | 11.23 |
| FCF yield | 10.46% |
| P/E | 14.8 |
| ROE | 5.47% |
| ROIC | 3.51% |
| net debt/EBITDA | 3.3 |
| interest coverage | 2.6 |
| insider % | — |
| div yield | 3.31% |
| payout | — |
| subscores | profitability=26.8 / earnings_consistency=94.0 / balance_sheet=57.9 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=88.0 |

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 4.18% | run-1 |
| FCF yield | 10.46% | run-1 |
| P/B | 1.32 | run-1 |
| P/E (ttm) | 14.8 | run-1 |
| div yield (ttm) | 3.31% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=4.47 | vi-flags |
| vs 52w range | 60% of range (lo 14.55 / hi 32.00, last 24.95) | bars |
| 6m momentum (adj) | 1.13% | bars |
| vs sma200 | below | bars |
| mkt cap | 103.89B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
