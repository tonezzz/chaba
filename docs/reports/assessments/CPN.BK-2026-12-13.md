---
sym: CPN.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — CPN.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Diversified
- Region guess: TH
- Business: Central Pattana Public Company Limited develops and manages real estate properties in Thailand. It constructs, develops, and manages shopping malls, office buildings, hotels, and residential projects for lease. The company also provides utility services in shopping centers, property management consulting, corporate, and food center services. In addition, it engages in the operation of play...
- Name: Central Pattana Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 85.7 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 64.75 |
| intrinsic value | 102.72 |
| FCF yield | 12.69% |
| P/E | 14.9 |
| ROE | 17.15% |
| ROIC | 6.91% |
| net debt/EBITDA | 3.7 |
| interest coverage | 5.5 |
| insider % | 49.68% |
| div yield | 3.71% |
| payout | 55.22% |
| subscores | profitability=18.0 / earnings_consistency=15.0 / balance_sheet=13.0 / moat_proxies=12.3 / owner_alignment=10.0 / valuation_mos=17.4 |

Note: alternate scorecard run scores this name 69.5 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.81% | run-1 |
| FCF yield | 12.69% | run-2 |
| P/B | 2.55 | run-1 |
| P/E (ttm) | 14.9 | run-2 |
| div yield (ttm) | 3.71% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=4.02 | vi-flags |
| vs 52w range | 76% of range (lo 50.81 / hi 69.25, last 64.75) | bars |
| 6m momentum (adj) | 0.78% | bars |
| vs sma200 | above | bars |
| mkt cap | 290.60B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
