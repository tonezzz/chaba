---
sym: LH.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — LH.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Land and Houses Public Company Limited, together with its subsidiaries, engages in the property development activities in Thailand and the United States of America. It operates through two segments, Real Estate Business, and Rental and Service Business. The Real Estate Business segment develops and sells single detached houses, duo homes, townhouses, and residence condominium projects. Its...
- Name: Land and Houses Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`vi-score-incremental-2026-12-19.json`, 2026-12-19)

| field | value |
|---|---|
| score | 53.0 |
| gate | False (scorecard vi-score-incremental-2026-12-19.json) |
| mos_flag | True |
| price | 3.62 |
| intrinsic value | 5.17 |
| FCF yield | -11.27% |
| P/E | 15.7 |
| ROE | 7.16% |
| ROIC | 1.04% |
| net debt/EBITDA | 9.1 |
| interest coverage | 0.8 |
| insider % | 39.35% |
| div yield | 4.42% |
| payout | — |
| subscores | profitability=25.7 / earnings_consistency=94.0 / balance_sheet=21.7 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=75.4 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `fcf_conversion` [medium] — cumulative OCF/NI = 0.53 over 5y (<0.8) — profits not cash-backed
- Info signals (not flags): capex_trajectory
- score_sanity: clean — bounds/plausibility/drift checks all pass (or name not in a committed scorecard)
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 6.35% | 1/P-E (run-2) |
| FCF yield | -11.27% | run-2 |
| P/B | — | — |
| P/E (ttm) | 15.7 | run-2 |
| div yield (ttm) | 4.42% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.30 | vi-flags |
| vs 52w range | 37% of range (lo 3.25 / hi 4.24, last 3.62) | bars |
| 6m momentum (adj) | 1.76% | bars |
| vs sma200 | above | bars |
| mkt cap | 43.26B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
