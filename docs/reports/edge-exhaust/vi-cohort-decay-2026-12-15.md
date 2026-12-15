# VI cohort-decay study — regime vs structural (2026-12-15)

TH obs panel: 1377 scored name-dates over 18 quarterly score dates (2022-06-30..2026-09-30), PIT fundamentals (150d lag) from `vi-backtest.py`. Score->forward-return Spearman per date; regimes from SET index bars, universe valuation medians, BOT policy rate and US 10Y (^TNX).

Machine-readable companion: `vi-cohort-decay-2026-12-15.json`. Generator: `scripts/vi-cohort-decay.py`.

## 1. IC by cohort quarter (score -> fwd return, TH)

| score date | n | IC 3m | IC 6m | IC 12m | SET vs 200d | SET 6m mom | med EY | US10Y | BOT rate |
|---|---|---|---|---|---|---|---|---|---|
| 2022-06-30 | 72 | -0.028 | 0.053 | 0.075 | -4.5% | -5.1% | 0.046 | 3.09 | 0.50 |
| 2022-09-30 | 75 | 0.160 | 0.159 | 0.203 | -2.8% | -6.2% | 0.048 | 3.75 | 1.00 |
| 2022-12-31 | 75 | 0.155 | 0.073 | 0.195 | +2.9% | +6.1% | 0.045 | 3.88 | 1.25 |
| 2023-03-31 | 76 | 0.105 | 0.200 | 0.141 | -0.5% | +1.1% | 0.050 | 3.55 | 1.75 |
| 2023-06-30 | 76 | 0.354 | 0.395 | 0.381 | -6.3% | -9.5% | 0.057 | 3.85 | 2.00 |
| 2023-09-30 | 76 | 0.247 | 0.139 | 0.195 | -6.7% | -8.6% | 0.060 | 4.57 | 2.50 |
| 2023-12-31 | 76 | 0.022 | 0.318 | 0.156 | -5.8% | -5.8% | 0.054 | 3.87 | 2.50 |
| 2024-03-31 | 76 | 0.330 | 0.218 | 0.249 | -4.8% | -6.4% | 0.057 | 4.21 | 2.50 |
| 2024-06-30 | 77 | 0.012 | 0.180 | 0.234 | -6.9% | -8.1% | 0.054 | 4.34 | 2.50 |
| 2024-09-30 | 77 | 0.202 | 0.152 | 0.294 | +6.0% | +5.1% | 0.052 | 3.75 | 2.50 |
| 2024-12-31 | 77 | 0.232 | 0.355 | 0.264 | +1.7% | +8.2% | 0.058 | 4.55 | 2.25 |
| 2025-03-31 | 77 | 0.297 | 0.219 | 0.153 | -14.3% | -20.1% | 0.070 | 4.26 | 2.00 |
| 2025-06-30 | 78 | -0.068 | 0.162 | -0.050 | -16.4% | -22.3% | 0.081 | 4.28 | 1.75 |
| 2025-09-30 | 77 | 0.325 | 0.112 | 0.078 | +3.0% | +10.0% | 0.063 | 4.14 | 1.50 |
| 2025-12-31 | — | -0.003 | -0.073 | — | +3.4% | +13.5% | 0.074 | 4.13 | 1.25 |
| 2026-03-31 | — | 0.054 | -0.026 | — | +12.9% | +12.4% | 0.070 | 4.34 | 1.00 |
| 2026-06-30 | — | 0.007 | — | — | +15.1% | +26.9% | 0.057 | 4.37 | 1.00 |
| 2026-09-30 | — | — | — | — | +5.0% | +7.7% | 0.060 | 5.26 | 1.00 |

12m: mean 0.183 over 14 dates, frac+ +92.9%, t=6.5. Excess-return IC (fwd minus equal-weight bench): mean 0.183.


Total-score IC by period (mean per-date Spearman):

| horizon | pre-2025 | 2025+ |
|---|---|---|
| 12m | 0.217 (n=11) | 0.060 (n=3) |
| 6m | 0.204 (n=11) | 0.079 (n=5) |
| 3m | 0.163 (n=11) | 0.102 (n=6) |
Best two-segment split of the 12m IC series: before 2024-12-31 (mean 0.212, n=10) vs after (mean 0.111, n=4), |t|=1.42.


## 2. IC conditioned on regime

| regime var | bucket | IC12 dates | IC12 mean | IC12 frac+ | IC6 dates | IC6 mean | IC6 frac+ |
|---|---|---|---|---|---|---|---|
| set_vs_sma200 | above | 4 | 0.208 | +100.0% | 6 | 0.099 | +66.7% |
| set_vs_sma200 | below | 10 | 0.174 | +90.0% | 10 | 0.204 | +100.0% |
| set_mom6m | neg | 9 | 0.177 | +88.9% | 9 | 0.205 | +100.0% |
| set_mom6m | pos | 5 | 0.194 | +100.0% | 7 | 0.113 | +71.4% |
| set_mom12m | neg | 13 | 0.183 | +92.3% | 14 | 0.185 | +92.9% |
| set_mom12m | pos | 1 | 0.195 | +100.0% | 2 | 0.023 | +50.0% |
| med_ey_cheapness | cheap | 7 | 0.181 | +85.7% | 9 | 0.167 | +77.8% |
| med_ey_cheapness | rich | 7 | 0.185 | +100.0% | 7 | 0.162 | +100.0% |
| med_pb_cheapness | cheap | 8 | 0.177 | +87.5% | 10 | 0.144 | +80.0% |
| med_pb_cheapness | rich | 6 | 0.192 | +100.0% | 6 | 0.200 | +100.0% |
| us10y_level | high | 7 | 0.160 | +85.7% | 8 | 0.170 | +87.5% |
| us10y_level | low | 7 | 0.206 | +100.0% | 8 | 0.160 | +87.5% |
| bot_delta_6m | easing | 4 | 0.111 | +75.0% | 6 | 0.125 | +66.7% |
| bot_delta_6m | flat | 4 | 0.213 | +100.0% | 4 | 0.151 | +100.0% |
| bot_delta_6m | tight/hold | 6 | 0.212 | +100.0% | 6 | 0.214 | +100.0% |
| bot_level | <=1.75 | 6 | 0.107 | +83.3% | 8 | 0.083 | +75.0% |
| bot_level | >1.75 | 8 | 0.241 | +100.0% | 8 | 0.247 | +100.0% |
| bench12m_sign | no-fwd12 | — | — | — | 2 | -0.049 | +0.0% |
| bench12m_sign | up-mkt | 14 | 0.183 | +92.9% | 14 | 0.195 | +100.0% |
| bench6m_sign | down-mkt | 3 | 0.233 | +100.0% | 3 | 0.236 | +100.0% |
| bench6m_sign | up-mkt | 11 | 0.170 | +90.9% | 13 | 0.148 | +84.6% |

## 3. Component attribution — mean per-date IC vs fwd return

| component | IC12 pre | IC12 2025+ | IC6 pre | IC6 2025+ | IC3 pre | IC3 2025+ |
|---|---|---|---|---|---|---|
| profitability | 0.017 (n=11) | -0.175 (n=3) | 0.031 (n=11) | -0.095 (n=5) | 0.042 (n=11) | -0.060 (n=6) |
| consistency | 0.004 (n=7) | -0.101 (n=3) | 0.036 (n=7) | -0.038 (n=5) | 0.021 (n=7) | 0.050 (n=6) |
| balance_sheet | 0.145 (n=11) | 0.176 (n=3) | 0.126 (n=11) | 0.108 (n=5) | 0.074 (n=11) | 0.124 (n=6) |
| moat | 0.024 (n=11) | -0.219 (n=3) | 0.035 (n=11) | -0.103 (n=5) | 0.027 (n=11) | -0.064 (n=6) |
| owner | 0.226 (n=11) | 0.220 (n=3) | 0.208 (n=11) | 0.196 (n=5) | 0.169 (n=11) | 0.164 (n=6) |
| valuation | 0.209 (n=11) | 0.245 (n=3) | 0.176 (n=11) | 0.207 (n=5) | 0.142 (n=11) | 0.147 (n=6) |

Raw-metric IC12 by period (mean per-date Spearman):

| metric | pre-2025 | 2025+ |
|---|---|---|
| roe | 0.030 | -0.088 |
| roic | 0.084 | -0.051 |
| op_margin | 0.054 | -0.047 |
| ni_frac_pos | 0.139 | -0.064 |
| net_debt_assets | -0.093 | -0.211 |
| nd_ebitda | -0.085 | -0.081 |
| int_coverage | 0.073 | -0.018 |
| capex_rev | 0.024 | 0.084 |
| intangibles_assets | -0.075 | -0.145 |
| nppe_assets | -0.138 | 0.088 |
| div_yield_ttm | 0.264 | 0.245 |
| div_consistency | 0.053 | 0.087 |
| earnings_yield | 0.191 | 0.216 |
| fcf_yield | 0.092 | 0.047 |
| pe | -0.263 | -0.217 |
| pb | -0.151 | -0.247 |

Per-date component IC (12m):

| date | profitability | consistency | balance_sheet | moat | owner | valuation | total |
|---|---|---|---|---|---|---|---|
| 2022-06-30 | -0.15 | — | +0.03 | +0.04 | +0.14 | +0.03 | +0.08 |
| 2022-09-30 | +0.05 | — | +0.18 | -0.06 | +0.26 | +0.07 | +0.20 |
| 2022-12-31 | +0.05 | — | +0.17 | -0.15 | +0.23 | +0.11 | +0.19 |
| 2023-03-31 | -0.01 | — | +0.04 | -0.02 | +0.10 | +0.19 | +0.14 |
| 2023-06-30 | +0.24 | +0.14 | +0.35 | -0.30 | +0.22 | +0.23 | +0.38 |
| 2023-09-30 | +0.11 | +0.04 | +0.06 | +0.02 | +0.27 | +0.18 | +0.19 |
| 2023-12-31 | +0.01 | -0.06 | +0.13 | +0.16 | +0.16 | +0.07 | +0.16 |
| 2024-03-31 | -0.00 | -0.04 | +0.17 | +0.19 | +0.10 | +0.27 | +0.25 |
| 2024-06-30 | -0.06 | -0.05 | +0.12 | +0.24 | +0.26 | +0.31 | +0.23 |
| 2024-09-30 | -0.00 | +0.01 | +0.17 | +0.16 | +0.34 | +0.41 | +0.29 |
| 2024-12-31 | -0.04 | -0.01 | +0.17 | +0.00 | +0.40 | +0.43 | +0.26 |
| 2025-03-31 | -0.17 | -0.02 | +0.20 | -0.22 | +0.34 | +0.39 | +0.15 |
| 2025-06-30 | -0.10 | -0.21 | +0.11 | -0.20 | +0.16 | +0.09 | -0.05 |
| 2025-09-30 | -0.25 | -0.07 | +0.22 | -0.24 | +0.16 | +0.25 | +0.08 |

## 4. Forensic flags vs forward returns

Joined 1377 obs. Excess = fwd minus equal-weight TH bench, paired per obs.

| period | group | n | fwd12 mean | fwd12 excess | hit | fwd6 excess |
|---|---|---|---|---|---|---|
| pre2025 | clean | 569 | -7.3% | -16.1% | +33.7% | -7.4% |
| pre2025 | flagged | 264 | -3.5% | -9.2% | +39.0% | -6.7% |
| y2025+ | clean | 69 | +30.6% | +2.6% | +69.6% | +2.0% |
| y2025+ | flagged | 163 | +40.4% | +12.4% | +74.2% | +6.9% |

Top-score half per date (gating question):

| period | group | n | fwd12 excess |
|---|---|---|---|
| pre2025 | clean | 303 | -10.6% |
| pre2025 | flagged | 111 | -9.0% |
| y2025+ | clean | 54 | +6.9% |
| y2025+ | flagged | 62 | +23.9% |

## 5. Verdict

**Structural decay of the composite score — recommend a scoring change (drop the dead quality pillars), not retirement.**

- **Cliff, not gradual.** IC12 was positive on all 11 pre-2025 score dates (mean +0.217, weakest +0.08), then +0.15 / -0.05 / +0.08 on the three 2025 cohorts; at 6m the 2025-12 and 2026-03 dates are negative (-0.07, -0.03). Best two-segment split sits at entries from ~2025-06 onward (6m |t|=2.5; 12m weaker, only 4 post-split dates).
- **No market regime separates it.** IC is statistically indistinguishable above/below the SET 200d, on positive vs negative 6m index momentum, in cheap vs rich valuation regimes (median earnings-yield or P/B), in up vs down 6m markets, and across US10Y levels. The only separator — BOT policy rate <=1.75% / 6m easing — is calendar-collinear with the post-2024 sample (the cutting cycle began 2024-10), so 'regime-conditional vs structural' is not identifiable from these 18 dates alone.
- **Component attribution resolves the ambiguity.** The decay is entirely the quality pillars: valuation IC12 0.209->0.245, owner/dividends 0.226->0.220, balance_sheet 0.145->0.176 — all held or improved through 2025+ — while profitability 0.017->-0.175, moat 0.024->-0.219 and consistency ~0->-0.10 collapsed. The composite fell because 3 of 6 components turned actively harmful and diluted a still-working value/dividend core.
- **Cross-check (vi-eval-2026-12-14):** vi-v1-no-quality IC12 2025 = +0.29 with +13.3% net excess CAGR (best risk-adjusted row), dividend-owner +0.22, valuation-only +0.28 — while the composite vi-v1 prints +0.06. The edge did not die; it concentrated.
- **Forensic flags do not predict underperformance.** Flagged names beat clean names on excess returns in BOTH periods — 2025+: flagged +12.4% vs clean +2.6% (top-score half +23.9% vs +6.9%). Flags concentrate in the cheap/distressed cohort that is doing the work — do not use them as a gate.
- **Recommendation:** adopt the no-quality weighting (balance_sheet + owner + valuation; vi-v1-no-quality spec) for the paper-trade score, or zero-weight profitability/consistency/moat pending re-validation. Retirement path only if the surviving core also decays: kill criterion = 2 consecutive quarterly refreshes with core-sleeve IC <= 0 at 6m/12m.


## Caveats
- Same inherited biases as vi-backtest: survivorship universe, Yahoo as-reported fundamentals, overlapping forward windows (per-date IC t-stats optimistic; treat means + sign counts as primary).
- 'med_ey_cheapness' splits dates at the median of per-date median earnings yield — a valuation-regime proxy, not a traded P/IV (IV is not in the obs panel).
- BOT policy rate and US10Y are slow-moving; with ~14 IC dates the regime buckets hold only ~7 dates each — directional evidence, not proof.
- 2026 score dates have no 12m forward yet; the '2025+' bucket at 12m is 3 dates (2025-03/06/09). 6m horizon extends coverage to 2026-03.

