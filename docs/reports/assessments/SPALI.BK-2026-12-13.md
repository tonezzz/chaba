---
sym: SPALI.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — SPALI.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Supalai Public Company Limited, together with its subsidiaries, engages in the property development business in Thailand and Australia. It operates through Real estate Business; and Hotel Business and Management segments. The company owns and operates housing projects, such as detached houses, duplex houses, townhouses, and condominiums under the Supalai brand name. It also develops office...
- Name: Supalai Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 69.9 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 15.10 |
| intrinsic value | 4.90 |
| FCF yield | 2.60% |
| P/E | 6.8 |
| ROE | 7.47% |
| ROIC | 4.10% |
| net debt/EBITDA | 6.0 |
| interest coverage | 6.2 |
| insider % | 46.81% |
| div yield | 8.28% |
| payout | 56.69% |
| subscores | profitability=12.3 / earnings_consistency=15.0 / balance_sheet=9.5 / moat_proxies=11.7 / owner_alignment=10.0 / valuation_mos=11.4 |

Note: alternate scorecard run scores this name 60.5 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=3  worst_severity=high
- Fired:
  - `fcf_conversion` [high] — cumulative OCF/NI = 0.23 over 5y (<0.8) — profits not cash-backed
  - `wc_drift` [medium] — receivables+inventory growing >1.3x revenue for 2+ consecutive years
  - `div_coverage` [high] — FCF/dividends = -0.04 (annual-3y) (<1.0) — payout exceeds cash generation (BANPU trap)
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 18.79% | run-1 |
| FCF yield | 2.60% | run-2 |
| P/B | 0.51 | run-1 |
| P/E (ttm) | 6.8 | run-2 |
| div yield (ttm) | 8.28% | run-2 |
| div coverage (FCF/div) | FIRED (high) — FCF/div=-0.04 | vi-flags |
| vs 52w range | 23% of range (lo 14.41 / hi 17.40, last 15.10) | bars |
| 6m momentum (adj) | 1.37% | bars |
| vs sma200 | below | bars |
| mkt cap | 28.72B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
