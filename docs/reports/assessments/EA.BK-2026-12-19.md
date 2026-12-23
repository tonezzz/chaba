---
sym: EA.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — EA.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Utilities` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Utilities (scorecard)  ⚠ inverted
- Industry: Utilities - Renewable
- Region guess: TH
- Business: Energy Absolute Public Company Limited, together with its subsidiaries, engages in the manufacture and distribution of crude palm oil, biodiesel, and glycerol products in Thailand. It operates through five segments: Manufacturing and distributing crude palm oil, biodiesel products, and pure glycerin products; Manufacturing and distributing electricity from solar and wind power and biomass;...
- Name: Energy Absolute Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`vi-score-incremental-2026-12-19.json`, 2026-12-19)

| field | value |
|---|---|
| score | 41.5 |
| gate | False (scorecard vi-score-incremental-2026-12-19.json) |
| mos_flag | True |
| price | 2.22 |
| intrinsic value | 4.01 |
| FCF yield | 16.28% |
| P/E | — |
| ROE | -14.60% |
| ROIC | -0.81% |
| net debt/EBITDA | — |
| interest coverage | -0.4 |
| insider % | 24.70% |
| div yield | 0.00% |
| payout | — |
| subscores | profitability=7.5 / earnings_consistency=47.0 / balance_sheet=25.5 / moat_proxies=32.5 / owner_alignment=64.5 / valuation=82.5 |
| data gaps | net_debt_ebitda |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (2/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- score_sanity: clean — bounds/plausibility/drift checks all pass (or name not in a committed scorecard)
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | — | — |
| FCF yield | 16.28% | run-2 |
| P/B | — | — |
| P/E (ttm) | — | — |
| div yield (ttm) | 0.00% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=3.61 | vi-flags |
| vs 52w range | 0% of range (lo 2.22 / hi 3.54, last 2.22) | bars |
| 6m momentum (adj) | -29.75% | bars |
| vs sma200 | below | bars |
| mkt cap | 16.49B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
