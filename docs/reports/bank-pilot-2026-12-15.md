# Bank pilot — BBL/KBANK fundamentals vs sector returns

Generated: 2026-12-15 12:23:43.365697

| bank | metric | follower | lead | n | r | t | p |
|---|---|---|---|---|---|---|---|
| BBL | credit_cost | banks | +1q | 20 | +0.56 | +3.8 | 0.000 |
| BBL | ecl_coverage_proxy | banks | +1q | 20 | +0.56 | +3.8 | 0.000 |
| BBL | deposit_growth | banks | +1q | 16 | -0.26 | -3.9 | 0.000 |
| BBL | net_profit_yoy | banks | +2q | 15 | -0.46 | -3.4 | 0.001 |
| KBANK | credit_cost | banks | +1q | 20 | -0.30 | -2.6 | 0.009 |
| KBANK | ecl_coverage_proxy | banks | +1q | 20 | -0.30 | -2.6 | 0.009 |
| BBL | nim_proxy | property_dev | +2q | 19 | -0.40 | -2.5 | 0.014 |
| KBANK | nim_proxy | property_dev | +1q | 20 | -0.31 | -2.3 | 0.023 |
| BBL | credit_cost | property_dev | +1q | 20 | +0.48 | +2.2 | 0.025 |
| BBL | ecl_coverage_proxy | property_dev | +1q | 20 | +0.48 | +2.2 | 0.025 |
| KBANK | net_profit_yoy | banks | +2q | 15 | -0.29 | -2.1 | 0.032 |
| KBANK | nim_proxy | property_dev | +2q | 19 | -0.30 | -2.1 | 0.035 |
| BBL | net_profit_yoy | banks | +1q | 16 | -0.33 | -2.1 | 0.037 |
| BBL | net_profit_yoy | property_dev | +1q | 16 | -0.32 | -2.0 | 0.049 |
| KBANK | nim_proxy | banks | +1q | 20 | -0.34 | -1.9 | 0.055 |
| KBANK | loan_growth_yoy | construction | +1q | 16 | -0.30 | -1.9 | 0.061 |
| KBANK | credit_cost | property_dev | +2q | 19 | -0.30 | -1.9 | 0.063 |
| KBANK | ecl_coverage_proxy | property_dev | +2q | 19 | -0.30 | -1.9 | 0.063 |
| KBANK | loan_growth_yoy | banks | +1q | 16 | -0.29 | -1.8 | 0.078 |
| KBANK | net_profit_yoy | property_dev | +1q | 16 | -0.08 | -1.6 | 0.115 |
| BBL | net_profit_yoy | property_dev | +2q | 15 | -0.18 | -1.5 | 0.123 |
| BBL | loan_growth_yoy | construction | +1q | 16 | +0.19 | +1.4 | 0.159 |
| KBANK | loan_growth_yoy | construction | +2q | 15 | +0.17 | +1.4 | 0.169 |
| BBL | nim_proxy | property_dev | +1q | 20 | -0.30 | -1.4 | 0.173 |
| KBANK | deposit_growth | property_dev | +1q | 16 | +0.25 | +1.3 | 0.179 |
| KBANK | credit_cost | property_dev | +1q | 20 | -0.13 | -1.2 | 0.229 |
| KBANK | ecl_coverage_proxy | property_dev | +1q | 20 | -0.13 | -1.2 | 0.229 |
| KBANK | deposit_growth | banks | +2q | 15 | +0.19 | +1.2 | 0.231 |
| BBL | loan_growth_yoy | construction | +2q | 16 | +0.11 | +1.2 | 0.238 |
| KBANK | credit_cost | construction | +2q | 19 | -0.13 | -1.1 | 0.255 |
| KBANK | ecl_coverage_proxy | construction | +2q | 19 | -0.13 | -1.1 | 0.255 |
| BBL | loan_growth_yoy | property_dev | +1q | 16 | +0.30 | +1.1 | 0.270 |
| BBL | net_profit_yoy | construction | +2q | 15 | -0.22 | -1.1 | 0.271 |
| BBL | deposit_growth | construction | +1q | 16 | -0.15 | -1.1 | 0.292 |
| KBANK | net_profit_yoy | property_dev | +2q | 15 | -0.16 | -1.0 | 0.309 |
| KBANK | deposit_growth | construction | +1q | 16 | +0.30 | +1.0 | 0.334 |
| BBL | loan_growth_yoy | banks | +2q | 16 | +0.21 | +0.9 | 0.358 |
| KBANK | credit_cost | construction | +1q | 20 | -0.13 | -0.9 | 0.360 |
| KBANK | ecl_coverage_proxy | construction | +1q | 20 | -0.13 | -0.9 | 0.360 |
| KBANK | nim_proxy | construction | +2q | 19 | -0.19 | -0.9 | 0.377 |

## Feasibility verdict (per series)

| series | verdict | how |
|---|---|---|
| loan book total + deposit total (BS) | scrapable | FINANCIAL_STATEMENTS xlsx in SET FIN zip; bank_fs_panel.py; 40/40 rows 2021Q4-2026Q3, 0 miss |
| interest income/expense -> NIM proxy | scrapable (proxy only) | IS sheet; true NIM needs avg-earning-assets denominator — proxy used, adequate for signal |
| ECL expense -> credit cost proxy | scrapable (proxy only) | IS 'ECL' line / avg loans; NOT the same as NPL formation — see below |
| net profit -> profit YoY | scrapable | IS sheet; restated-as-filed, PIT via zip date |
| loan growth by segment (corp/SME/retail/mortgage/hire-purchase) | dead-end via FIN zips | segment tables live in NOTES.DOC (binary Word) and analyst-meeting PDFs — not in structured xlsx; would need PDF/antiword pipeline per bank |
| NPL ratio / NPL formation / coverage ratio | dead-end via FIN zips | not in FINANCIAL_STATEMENTS sheets for BBL/KBANK; NPL outstanding is in BOT aggregate tables (harvested: rid 794/795/796) but per-bank NPL needs notes-section parsing or manual seed |
| stated loan-growth guidance | manual-seed | forward-looking text in analyst-meeting decks / MD&A — parseable but brittle; v0 = hand-seeded CSV per quarter |
| quarterly filing cadence / PIT safety | scrapable | SET FIN zip filename carries filing date; quarter dedupe prefers IS-complete then latest |

## Verdict

Per-bank FS harvesting is CHEAP and PIT-safe for headline lines (loans, deposits, NIM/credit-cost proxies, profit) — bank_fs_panel.py produced 40 rows with zero misses. The series that matter MOST for the credit-channel question (segment loan growth, NPL formation, coverage, guidance) are NOT in the structured sheets — they live in NOTES.DOC/PDFs. Pilot stats: 72 tests, 14 at p<0.05 but n~17-19 and unadjusted for multiplicity — treat as hypothesis-generating only. Strongest: BBL credit_cost -> banks +1q (r=+0.56, p<0.001) and BBL/KBANK nim_proxy -> property_dev +1-2q (r~-0.3..-0.4). Recommend: keep BOT aggregate credit as the primary trigger series; per-bank segment/NPL harvest needs a PDF pipeline (separate card) or manual seed for 2 banks x ~20q.

_Pilot-grade: n~17-19, unadjusted for multiple testing (72 tests). See JSON for full matrix._
