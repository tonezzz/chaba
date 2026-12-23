---
sym: PTT.BK
date: 2026-12-13
verdict: "watch"
generated_by: scripts/vi-assess.py
---

# VI assessment — PTT.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Energy (scorecard)
- Industry: Oil & Gas Integrated
- Region guess: TH
- Business: PTT Public Company Limited engages in petroleum business in Thailand, Asia, Europe, America, and internationally. It is involved in the exploration and production of petroleum; natural gas procurement, pipeline transmission, distribution, and separation activities; and management and maintenance services of port, LNG storage, and LNG station; and cooling management and other related...
- Name: PTT Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 76.2 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 37.80 |
| intrinsic value | 56.31 |
| FCF yield | 11.92% |
| P/E | 7.5 |
| ROE | 8.00% |
| ROIC | 5.73% |
| net debt/EBITDA | 2.0 |
| interest coverage | 3.5 |
| insider % | 56.71% |
| div yield | 7.41% |
| payout | 51.29% |
| subscores | profitability=13.5 / earnings_consistency=15.0 / balance_sheet=14.6 / moat_proxies=3.8 / owner_alignment=10.0 / valuation_mos=19.3 |

Note: alternate scorecard run scores this name 72.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 9.10% | run-1 |
| FCF yield | 11.92% | run-2 |
| P/B | 0.90 | run-1 |
| P/E (ttm) | 7.5 | run-2 |
| div yield (ttm) | 7.41% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.35 | vi-flags |
| vs 52w range | 68% of range (lo 28.30 / hi 42.25, last 37.80) | bars |
| 6m momentum (adj) | 7.18% | bars |
| vs sma200 | above | bars |
| mkt cap | 1,070.66B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[x] watch`  `[ ] reject`
- Size / entry plan: paper-track only — no position
- What would change my mind: dividend staying funded through the
  energy-transition pressure on refining + cash build allowing
  buybacks/special dividends. Political adjacency is the unpriced
  risk — every administration renegotiates its deals. First
  quasi-sovereign name in the verdict set — baseline judgment
  before OPS-2463 political-alignment cluster data arrives.
