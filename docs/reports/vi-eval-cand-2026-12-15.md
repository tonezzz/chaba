# vi-eval scoreboard — strategy evaluation (2026-12-15)

TH universe 80 names, 10 quarterly score dates (2022-06-30..2024-09-30), PIT fundamentals (150d lag), adjclose total return. Harness: scripts/vi-evaluate.py (DEV-2430 slice 1).

Sealed OOS window (2024-12-31..2026-09-30, 8 quarter-ends) is excluded from this tuning view — evaluated only by the monthly vi-eval-refresh job; verdicts stay job-local (docs/kb/skill-gym.md).

Every strategy is reduced to a per-date cross-sectional signal and evaluated through the identical path. Random-control shows what luck looks like — any strategy not clearly beating it on multiple measures is not evidence of edge.

## Scoreboard (ranked by net excess CAGR @ 0.15% round-trip cost)

| # | strategy | IC mean (12m) | ICIR | IC+ frac | IC by year (12m) | Q5-Q1 (12m) | hit% | CAGR net | **excess net** | Sharpe | maxDD | turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | dividend-owner | 0.188 | 2.46 | +100% | 2022:+0.21 2023:+0.18 2024:+0.18 | +9.9% | +61% | +11.1% | **+14.1%** | 0.84 | -7.1% | +34% |
| 2 | skill-dividend-owner | 0.188 | 2.46 | +100% | 2022:+0.21 2023:+0.18 2024:+0.18 | +9.9% | +61% | +11.1% | **+14.1%** | 0.84 | -7.1% | +34% |
| 3 | vi-v1-no-valuation | 0.157 | 1.81 | +100% | 2022:+0.14 2023:+0.17 2024:+0.16 | +7.2% | +57% | +10.2% | **+13.2%** | 0.80 | -8.8% | +10% |
| 4 | mom-6-1 | 0.157 | 1.15 | +90% | 2022:+0.12 2023:+0.14 2024:+0.22 | +7.5% | +50% | +9.3% | **+12.2%** | 0.91 | -5.1% | +49% |
| 5 | vi-v1-no-quality | 0.229 | 2.39 | +100% | 2022:+0.17 2023:+0.21 2024:+0.31 | +16.1% | +67% | +7.6% | **+10.6%** | 0.72 | -5.4% | +11% |
| 6 | skill-vi-v1-no-quality | 0.229 | 2.39 | +100% | 2022:+0.17 2023:+0.21 2024:+0.31 | +16.1% | +67% | +7.6% | **+10.6%** | 0.72 | -5.4% | +11% |
| 7 | skill-vi-no-consistency | 0.222 | 2.63 | +100% | 2022:+0.16 2023:+0.22 2024:+0.29 | +13.6% | +64% | +6.9% | **+9.9%** | 0.60 | -7.5% | +13% |
| 8 | mom-12-1 | 0.199 | 1.79 | +100% | 2022:+0.09 2023:+0.22 2024:+0.27 | +11.2% | +59% | +6.1% | **+9.1%** | 0.90 | -6.3% | +38% |
| 9 | skill-vi-reweight-b | 0.239 | 2.81 | +100% | 2022:+0.17 2023:+0.22 2024:+0.32 | +15.5% | +65% | +6.0% | **+9.0%** | 0.57 | -5.1% | +10% |
| 10 | vi-v2 | 0.216 | 2.55 | +100% | 2022:+0.16 2023:+0.22 2024:+0.26 | +7.9% | +62% | +5.1% | **+8.0%** | 0.47 | -7.5% | +11% |
| 11 | valuation-only | 0.182 | 1.67 | +100% | 2022:+0.08 2023:+0.17 2024:+0.30 | +10.3% | +56% | +3.8% | **+6.7%** | 0.37 | -7.8% | +13% |
| 12 | vi-v1 | 0.213 | 2.55 | +100% | 2022:+0.16 2023:+0.22 2024:+0.26 | +7.3% | +60% | +3.7% | **+6.7%** | 0.37 | -7.5% | +10% |
| 13 | balance-sheet-only | 0.047 | 0.33 | +60% | 2022:+0.06 2023:+0.09 2024:-0.03 | +2.0% | +49% | +2.0% | **+4.9%** | 0.20 | -11.9% | +2% |
| 14 | quality-profitability | 0.059 | 0.47 | +70% | 2022:+0.02 2023:+0.11 2024:+0.03 | -2.1% | +52% | -0.4% | **+2.5%** | 0.05 | -18.4% | +8% |
| 15 | low-vol | 0.139 | 0.97 | +80% | 2022:+0.05 2023:+0.08 2024:+0.30 | +2.1% | +54% | -1.2% | **+1.8%** | -0.06 | -15.0% | +20% |
| 16 | random-control | 0.033 | 0.47 | +80% | 2022:+0.00 2023:+0.04 2024:+0.05 | +3.5% | +45% | -1.2% | **+1.8%** | 0.02 | -16.5% | +85% |
| 17 | consistency-only | 0.019 | 0.27 | +50% | 2023:+0.05 2024:-0.01 | -9.9% | +47% | — | **—** | — | — | — |

## Per-horizon IC detail

| strategy | horizon | n obs | dates | IC mean | t | IC+ frac | Q5-Q1 |
|---|---|---|---|---|---|---|---|
| vi-v1 | 3m | 756 | 10 | 0.152 | 3.5 | +90% | +2.6% |
| vi-v1 | 6m | 756 | 10 | 0.182 | 5.4 | +100% | +4.9% |
| vi-v1 | 12m | 756 | 10 | 0.213 | 8.1 | +100% | +7.3% |
| vi-v2 | 3m | 756 | 10 | 0.156 | 3.7 | +90% | +2.9% |
| vi-v2 | 6m | 756 | 10 | 0.187 | 5.6 | +100% | +5.4% |
| vi-v2 | 12m | 756 | 10 | 0.216 | 8.0 | +100% | +7.9% |
| vi-v1-no-valuation | 3m | 756 | 10 | 0.121 | 2.3 | +70% | +4.1% |
| vi-v1-no-valuation | 6m | 756 | 10 | 0.145 | 3.7 | +90% | +5.9% |
| vi-v1-no-valuation | 12m | 756 | 10 | 0.157 | 5.7 | +100% | +7.2% |
| vi-v1-no-quality | 3m | 756 | 10 | 0.147 | 3.4 | +70% | +3.6% |
| vi-v1-no-quality | 6m | 756 | 10 | 0.189 | 5.7 | +100% | +8.1% |
| vi-v1-no-quality | 12m | 756 | 10 | 0.229 | 7.5 | +100% | +16.1% |
| valuation-only | 3m | 756 | 10 | 0.118 | 3.5 | +90% | +1.2% |
| valuation-only | 6m | 756 | 10 | 0.142 | 4.0 | +100% | +2.8% |
| valuation-only | 12m | 756 | 10 | 0.182 | 5.3 | +100% | +10.3% |
| quality-profitability | 3m | 627 | 10 | 0.057 | 1.0 | +60% | +1.4% |
| quality-profitability | 6m | 627 | 10 | 0.060 | 1.1 | +60% | +0.3% |
| quality-profitability | 12m | 627 | 10 | 0.059 | 1.5 | +70% | -2.1% |
| consistency-only | 3m | 450 | 6 | 0.024 | 0.4 | +67% | -1.5% |
| consistency-only | 6m | 450 | 6 | 0.028 | 0.6 | +67% | -3.9% |
| consistency-only | 12m | 450 | 6 | 0.019 | 0.7 | +50% | -9.9% |
| balance-sheet-only | 3m | 627 | 10 | 0.039 | 0.5 | +60% | +1.2% |
| balance-sheet-only | 6m | 627 | 10 | 0.059 | 1.1 | +50% | +1.2% |
| balance-sheet-only | 12m | 627 | 10 | 0.047 | 1.0 | +60% | +2.0% |
| dividend-owner | 3m | 790 | 10 | 0.149 | 4.9 | +90% | +6.2% |
| dividend-owner | 6m | 790 | 10 | 0.168 | 6.9 | +100% | +7.5% |
| dividend-owner | 12m | 790 | 10 | 0.188 | 7.8 | +100% | +9.9% |
| mom-12-1 | 3m | 728 | 10 | 0.058 | 0.7 | +70% | +2.0% |
| mom-12-1 | 6m | 728 | 10 | 0.107 | 1.7 | +50% | +4.6% |
| mom-12-1 | 12m | 728 | 10 | 0.199 | 5.7 | +100% | +11.2% |
| mom-6-1 | 3m | 736 | 10 | 0.082 | 1.3 | +50% | +2.7% |
| mom-6-1 | 6m | 736 | 10 | 0.091 | 2.0 | +70% | +3.6% |
| mom-6-1 | 12m | 736 | 10 | 0.157 | 3.6 | +90% | +7.5% |
| low-vol | 3m | 739 | 10 | 0.041 | 0.8 | +60% | -2.5% |
| low-vol | 6m | 739 | 10 | 0.064 | 1.3 | +60% | -2.6% |
| low-vol | 12m | 739 | 10 | 0.139 | 3.1 | +80% | +2.1% |
| random-control | 3m | 790 | 10 | 0.016 | 0.6 | +40% | +0.6% |
| random-control | 6m | 790 | 10 | 0.027 | 1.0 | +70% | +0.7% |
| random-control | 12m | 790 | 10 | 0.033 | 1.5 | +80% | +3.5% |
| skill-dividend-owner | 3m | 790 | 10 | 0.149 | 4.9 | +90% | +6.2% |
| skill-dividend-owner | 6m | 790 | 10 | 0.168 | 6.9 | +100% | +7.5% |
| skill-dividend-owner | 12m | 790 | 10 | 0.188 | 7.8 | +100% | +9.9% |
| skill-vi-no-consistency | 3m | 756 | 10 | 0.156 | 3.8 | +80% | +4.5% |
| skill-vi-no-consistency | 6m | 756 | 10 | 0.188 | 5.9 | +100% | +8.3% |
| skill-vi-no-consistency | 12m | 756 | 10 | 0.222 | 8.3 | +100% | +13.6% |
| skill-vi-reweight-b | 3m | 756 | 10 | 0.168 | 5.0 | +100% | +4.4% |
| skill-vi-reweight-b | 6m | 756 | 10 | 0.203 | 7.4 | +100% | +8.0% |
| skill-vi-reweight-b | 12m | 756 | 10 | 0.239 | 8.9 | +100% | +15.5% |
| skill-vi-v1-no-quality | 3m | 756 | 10 | 0.147 | 3.4 | +70% | +3.6% |
| skill-vi-v1-no-quality | 6m | 756 | 10 | 0.189 | 5.7 | +100% | +8.1% |
| skill-vi-v1-no-quality | 12m | 756 | 10 | 0.229 | 7.5 | +100% | +16.1% |

## Cost sensitivity (excess CAGR, net)

| strategy | gross excess | net @0.15% | net @0.30% |
|---|---|---|---|
| vi-v1 | +6.8% | +6.7% | +6.6% |
| vi-v2 | +8.1% | +8.0% | +8.0% |
| vi-v1-no-valuation | +13.2% | +13.2% | +13.1% |
| vi-v1-no-quality | +10.6% | +10.6% | +10.5% |
| valuation-only | +6.8% | +6.7% | +6.6% |
| quality-profitability | +2.6% | +2.5% | +2.5% |
| consistency-only | — | — | — |
| balance-sheet-only | +4.9% | +4.9% | +4.9% |
| dividend-owner | +14.3% | +14.1% | +13.9% |
| mom-12-1 | +9.3% | +9.1% | +8.9% |
| mom-6-1 | +12.6% | +12.2% | +11.9% |
| low-vol | +1.9% | +1.8% | +1.7% |
| random-control | +2.3% | +1.8% | +1.3% |
| skill-dividend-owner | +14.3% | +14.1% | +13.9% |
| skill-vi-no-consistency | +10.0% | +9.9% | +9.8% |
| skill-vi-reweight-b | +9.1% | +9.0% | +8.9% |
| skill-vi-v1-no-quality | +10.6% | +10.6% | +10.5% |

## Statistical confidence (slice 2 — DEV-2430)

Bootstrap over quarterly periods (n=2000, paired indices) of net excess CAGR @0.15% cost. Sign test = two-sided exact binomial on per-period paired diffs. PSR/DSR per Bailey & Lopez de Prado: DSR >= 0.95 means the Sharpe clears the expected best-of-N-trials null at 95%.

| strategy | excess CI [p5, p95] | frac>0 | vs vi-v1 diff CI | sign p | vs random diff CI | sign p | PSR | DSR | verdict |
|---|---|---|---|---|---|---|---|---|---|
| vi-v1 | [+1.2%, +12.4%] | +97% | (baseline) | — | [-3.1%, +12.2%] | 0.754 | 0.71 | 0.37 | CI+ |
| vi-v2 | [+3.3%, +12.9%] | +100% | [-0.0%, +3.0%] | 0.109 | [-1.4%, +13.0%] | 0.754 | 0.77 | 0.43 | CI+ |
| vi-v1-no-valuation | [+5.4%, +21.0%] | +100% | [-0.1%, +13.9%] | 0.344 | [+0.2%, +22.1%] | 0.754 | 0.87 | 0.62 | CI+ |
| vi-v1-no-quality | [+5.9%, +15.4%] | +100% | [+0.5%, +6.9%] | 0.344 | [+0.6%, +16.2%] | 0.754 | 0.89 | 0.58 | CI+ >vi-v1 |
| valuation-only | [+1.8%, +12.9%] | +99% | [-4.5%, +4.9%] | 1.000 | [-3.7%, +13.4%] | 0.754 | 0.71 | 0.36 | CI+ |
| quality-profitability | [-5.8%, +12.3%] | +67% | [-12.6%, +5.4%] | 0.754 | [-10.0%, +12.2%] | 0.754 | 0.53 | 0.21 | — |
| consistency-only | — | — | — | — | — | — | — | — | — |
| balance-sheet-only | [-9.1%, +20.1%] | +71% | [-12.8%, +10.4%] | 1.000 | [-12.4%, +19.0%] | 0.754 | 0.61 | 0.28 | — |
| dividend-owner | [+7.4%, +22.0%] | +100% | [+2.8%, +12.6%] | 0.021 | [+4.2%, +20.4%] | 0.344 | 0.90 | 0.65 | CI+ >vi-v1 |
| mom-12-1 | [-0.7%, +17.8%] | +94% | [-9.1%, +14.0%] | 0.754 | [-8.1%, +21.1%] | 0.754 | 0.89 | 0.65 | — |
| mom-6-1 | [+1.3%, +24.5%] | +98% | [-7.4%, +20.4%] | 0.754 | [-4.8%, +26.8%] | 1.000 | 0.93 | 0.69 | CI+ |
| low-vol | [-2.3%, +6.0%] | +76% | [-13.3%, +2.9%] | 0.754 | [-8.1%, +6.4%] | 0.754 | 0.46 | 0.17 | — |
| random-control | [-4.3%, +9.3%] | +69% | [-12.2%, +3.1%] | 0.754 | (baseline) | — | 0.49 | 0.19 | — |
| skill-dividend-owner | [+7.4%, +22.0%] | +100% | [+2.8%, +12.6%] | 0.021 | [+4.2%, +20.4%] | 0.344 | 0.90 | 0.65 | CI+ >vi-v1 |
| skill-vi-no-consistency | [+6.4%, +13.5%] | +100% | [-0.9%, +8.0%] | 0.754 | [-0.3%, +16.0%] | 0.754 | 0.84 | 0.50 | CI+ |
| skill-vi-reweight-b | [+5.9%, +12.1%] | +100% | [-1.7%, +6.4%] | 1.000 | [-0.4%, +13.8%] | 0.754 | 0.83 | 0.48 | CI+ |
| skill-vi-v1-no-quality | [+5.9%, +15.4%] | +100% | [+0.5%, +6.9%] | 0.344 | [+0.6%, +16.2%] | 0.754 | 0.89 | 0.58 | CI+ >vi-v1 |

Read: a strategy decision-grade positive needs CI p5 > 0 AND DSR >= 0.95 AND a positive paired diff vs both baselines. With overlapping quarterly windows the bootstrap understates dependence — treat p5s as optimistic; slice 3+ can add block bootstrap.


## Caveats (inherited from vi-backtest method)

- Survivorship-biased universe (today's liquid SET names).
- Yahoo restatements leak into 'PIT' fundamentals.
- Overlapping forward windows across quarterly dates -> t-stats optimistic; IC distribution + quintile spreads primary.
- Portfolio sim compounds quarterly 3m forwards — no slippage beyond the flat cost drag, equal-weight assumption.
- Multiple-testing correction now present (DSR above) but only across the 17 strategies IN THIS RUN — every variant ever tried informally also counts as a trial and is not in N. Treat DSR as a floor on skepticism, not a ceiling.
