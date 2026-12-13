---
sym: TOP.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — TOP.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).

## 1. BUSINESS

- Sector: Energy (scorecard)
- Industry: Oil & Gas Refining & Marketing
- Region guess: TH
- Business: Thai Oil Public Company Limited, together with its subsidiaries, engages in the oil refining and distributions, petrochemicals, lube base oil, and other businesses in Thailand, Indonesia, and internationally. It operates through Oil Refinery, Lube Base Oil Refinery, Aromatics and LAB, Power Generation, Solvent, Ethanol, Olefins, and Others segments. The company offers refined fuels, including...
- Name: Thai Oil Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 70.0 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 52.25 |
| intrinsic value | 213.26 |
| FCF yield | 32.65% |
| P/E | 2.4 |
| ROE | 8.48% |
| ROIC | 2.97% |
| net debt/EBITDA | 4.0 |
| interest coverage | 2.8 |
| insider % | 52.59% |
| div yield | 5.36% |
| payout | 11.12% |
| subscores | profitability=11.8 / earnings_consistency=15.0 / balance_sheet=10.3 / moat_proxies=2.9 / owner_alignment=10.0 / valuation_mos=20.0 |

Note: alternate scorecard run scores this name 68.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI max/min = 3.3x over 5y (>3x) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 12.56% | run-1 |
| FCF yield | 32.65% | run-2 |
| P/B | 0.54 | run-1 |
| P/E (ttm) | 2.4 | run-2 |
| div yield (ttm) | 5.36% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=4.67 | vi-flags |
| vs 52w range | 44% of range (lo 32.44 / hi 77.75, last 52.25) | bars |
| 6m momentum (adj) | 16.02% | bars |
| vs sma200 | below | bars |
| mkt cap | 116.72B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
