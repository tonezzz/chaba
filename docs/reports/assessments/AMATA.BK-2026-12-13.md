---
sym: AMATA.BK
date: 2026-12-13
verdict: "watch"
generated_by: scripts/vi-assess.py
---

# VI assessment — AMATA.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Amata Corporation Public Company Limited, together with its subsidiaries, engages in industrial estate development in Thailand and internationally. It is involved in construction of factory for rent; production, distribution, and treatment of water for industrial use; generation and distribution of electricity from solar power; private education; commercial development; development of real...
- Name: Amata Corporation Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 87.5 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 24.50 |
| intrinsic value | 85.13 |
| FCF yield | 27.80% |
| P/E | 5.3 |
| ROE | 13.38% |
| ROIC | 8.57% |
| net debt/EBITDA | 3.5 |
| interest coverage | 7.2 |
| insider % | 40.59% |
| div yield | 5.51% |
| payout | 29.40% |
| subscores | profitability=17.8 / earnings_consistency=15.0 / balance_sheet=13.0 / moat_proxies=11.8 / owner_alignment=10.0 / valuation_mos=19.9 |

Note: alternate scorecard run scores this name 74.1 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 8.87% | run-1 |
| FCF yield | 27.80% | run-2 |
| P/B | 1.06 | run-1 |
| P/E (ttm) | 5.3 | run-2 |
| div yield (ttm) | 5.51% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=9.68 | vi-flags |
| vs 52w range | 52% of range (lo 14.07 / hi 34.25, last 24.50) | bars |
| 6m momentum (adj) | -2.93% | bars |
| vs sma200 | below | bars |
| mkt cap | 28.17B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[x] watch`  `[ ] reject`
- Size / entry plan: paper-track only — no position
- What would change my mind: FDI/BOI factory announcements converting
  to actual land sales at estates (the OPS-2460 pipeline will track
  exactly this), bank credit growth re-accelerating. The inverted-sector
  warning keeps this at watch despite the cheapest-looking numbers in
  the whole assessment set — score 87.5 + zero flags inside a sector
  where the machine score historically anti-predicts. This verdict is
  the collision test: fundamentals vs sector inversion.
