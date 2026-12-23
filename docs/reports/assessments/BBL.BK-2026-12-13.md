---
sym: BBL.BK
date: 2026-12-13
verdict: "watch"
generated_by: scripts/vi-assess.py
---

# VI assessment — BBL.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).

## 1. BUSINESS

- Sector: Financial Services (scorecard)
- Industry: Banks - Regional
- Region guess: TH
- Business: Bangkok Bank Public Company Limited provides various commercial banking products and services in Thailand and internationally. It operates through Domestic Banking, International Banking, Investment Banking, and Others segments. The company provides various personal banking products and services, including savings, current, fixed deposit, foreign currency deposit, securities trading, and other...
- Name: Bangkok Bank Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 67.2 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 179.00 |
| intrinsic value | 301.27 |
| FCF yield | 13.46% |
| P/E | 9.1 |
| ROE | 8.02% |
| ROIC | 0.00% |
| net debt/EBITDA | — |
| interest coverage | — |
| insider % | 14.15% |
| div yield | 5.59% |
| payout | 50.58% |
| subscores | profitability=10.2 / earnings_consistency=15.0 / balance_sheet=7.0 / moat_proxies=7.3 / owner_alignment=8.8 / valuation_mos=18.9 |
| data gaps | no EBITDA |

Note: alternate scorecard run scores this name 61.3 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 12.96% | run-1 |
| FCF yield | 13.46% | run-2 |
| P/B | 0.58 | run-1 |
| P/E (ttm) | 9.1 | run-2 |
| div yield (ttm) | 5.59% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.32 | vi-flags |
| vs 52w range | 60% of range (lo 146.53 / hi 200.89, last 179.00) | bars |
| 6m momentum (adj) | 6.40% | bars |
| vs sma200 | above | bars |
| mkt cap | 341.68B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[x] watch`  `[ ] reject`
- Size / entry plan: paper-track only — no position
- What would change my mind: credit growth re-accelerating system-wide
  (the trigger in my other verdicts — BBL is the source of that signal)
  + NIM stabilizing. Gate-passing, non-inverted sector, 5.6% dividend —
  strongest machine case in the verdict set so far. BBLs loan book IS
  the macro signal the other watch verdicts are waiting on.
