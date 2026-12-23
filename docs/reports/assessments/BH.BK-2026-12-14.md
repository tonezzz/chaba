---
sym: BH.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BH.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Healthcare` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Healthcare (scorecard)  ⚠ inverted
- Industry: Medical Care Facilities
- Region guess: TH
- Business: Bumrungrad Hospital Public Company Limited owns and operates hospitals and healthcare centers in Thailand and internationally. It offers services in the areas of allergy, arrhythmia, behavioural health, breast, home, heart valve, robotic surgery, rehabilitation, spine, pediatrics, colorectal surgery, complex coronary artery intervention, comprehensive sleep, cornea transplant, dental,...
- Name: Bumrungrad Hospital Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 82.0 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 186.00 |
| intrinsic value | 96.80 |
| FCF yield | 4.16% |
| P/E | 21.2 |
| ROE | 24.34% |
| ROIC | 29.19% |
| net debt/EBITDA | -0.7 |
| interest coverage | 1,372.4 |
| insider % | 13.60% |
| div yield | 4.30% |
| payout | 79.64% |
| subscores | profitability=19.9 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=8.5 / owner_alignment=8.7 / valuation_mos=9.9 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 4.73% | 1/P-E (run-2) |
| FCF yield | 4.16% | run-2 |
| P/B | — | — |
| P/E (ttm) | 21.2 | run-2 |
| div yield (ttm) | 4.30% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 79% of range (lo 126.95 / hi 203.00, last 187.00) | bars |
| 6m momentum (adj) | 7.20% | bars |
| vs sma200 | above | bars |
| mkt cap | 148.66B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
