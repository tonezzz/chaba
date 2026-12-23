---
sym: BCPG.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BCPG.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Utilities` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Utilities (sector-decay supplement)  ⚠ inverted
- Industry: —
- Region guess: TH
- Business: — (no longBusinessSummary in cache; run with network or on a host holding data/vi-score/fundamentals)

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 59.7 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 6.44 |
| intrinsic value | 4.67 |
| FCF yield | 9.46% |
| P/E | 6.9 |
| ROE | 3.04% |
| ROIC | 1.32% |
| net debt/EBITDA | 5.5 |
| interest coverage | 0.8 |
| insider % | — |
| div yield | 6.21% |
| payout | — |
| subscores | profitability=17.0 / earnings_consistency=94.0 / balance_sheet=38.9 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=100.0 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI max/min = 3.1x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 6.53% | run-1 |
| FCF yield | 9.46% | run-1 |
| P/B | 0.64 | run-1 |
| P/E (ttm) | 6.9 | run-1 |
| div yield (ttm) | 6.21% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=2.34 | vi-flags |
| price trend | — (no bars cache/fetch) | — |
| mkt cap | 19.29B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
