# Meta-policy sim — pre-registered switching rules + oracle

Card `trading-meta-policy-chess-layer` phases 2-3 + expansion (2026-12-25). Window 2007-01-03 -> 2026-12-23 on the Phase-0 sleeve tapes.

## Policies

| policy | nav | tot% | CAGR% | Sharpe(d) | maxDD% | cost_bps | switches | regime flips |
|---|---|---|---|---|---|---|---|---|
| always-sector-mom12 | 7.3792 | 637.92 | 10.53 | 0.772 | -33.72 | 5.0 | 1 | 81 |
| always-gold-thb-bh | 5.5507 | 455.07 | 8.96 | 0.557 | -34.07 | 20.0 | 1 | 81 |
| ew3-sector-gold-cash | 3.9068 | 290.68 | 7.06 | 0.898 | -13.16 | 10.0 | 1 | 81 |
| meta-regime-gate-flat | 1.072 | 7.2 | 0.35 | 0.085 | -26.3 | 875.3 | 44 | 81 |
| meta-regime-gate-gold | 2.2087 | 120.87 | 4.05 | 0.362 | -27.89 | 2589.5 | 148 | 81 |
| meta-dual-momentum | 8.5386 | 753.86 | 11.34 | 0.689 | -39.51 | 209.0 | 24 | 81 |
| meta-vol-target | 4.6642 | 366.42 | 8.02 | 0.792 | -30.02 | 416.8 | 140 | 81 |
| meta-dd-breaker | 2.8593 | 185.93 | 5.4 | 0.518 | -36.38 | 155.9 | 14 | 81 |
| meta-cadence-dual-mom | 16.1649 | 1516.49 | 14.95 | 0.869 | -47.49 | 1030.8 | 111 | 81 |
| oracle | 20322.2577 | 2032125.77 | 64.33 | 3.145 | -11.39 | 448.6 | 147 | 81 |

## Verdict (in-sample)

- best rule by Sharpe: `meta-cadence-dual-mom`; by CAGR: `meta-cadence-dual-mom`
- incumbent always-sector-mom12: Sharpe 0.772, CAGR 10.53%, maxDD -33.72%
- oracle ceiling: CAGR 64.33% — headroom vs best rule 49.38pp
- note: in-sample: meta-vol-target, meta-cadence-dual-mom beat the always-sector-mom12 incumbent on Sharpe; meta-cadence-dual-mom leads rules on CAGR (14.95% vs incumbent 10.53%). Phase-4 promotion gate is forward-OOS calendar time plus the DSR trial-count bar — this sim is selection evidence only, not a promotion.

## Survivor correlation (monthly, common window)

n_months=54

| sleeve |sector-mom12|sector-mom12-ls|vi-quality-value|mai-dual-mom|mai-dual-mom-sma200|gold-thb-bh|mai-proxy-ew|
|---|---|---|---|---|---|---|---|
| sector-mom12 | 1.0 | 0.464 | 0.415 | 0.19 | 0.214 | -0.037 | 0.233 |
| sector-mom12-ls | 0.464 | 1.0 | -0.239 | -0.169 | -0.156 | -0.085 | -0.138 |
| vi-quality-value | 0.415 | -0.239 | 1.0 | -0.101 |  | 0.079 | -0.12 |
| mai-dual-mom | 0.19 | -0.169 | -0.101 | 1.0 | 0.976 | -0.132 | 0.902 |
| mai-dual-mom-sma200 | 0.214 | -0.156 |  | 0.976 | 1.0 | -0.097 | 0.903 |
| gold-thb-bh | -0.037 | -0.085 | 0.079 | -0.132 | -0.097 | 1.0 | -0.104 |
| mai-proxy-ew | 0.233 | -0.138 | -0.12 | 0.902 | 0.903 | -0.104 | 1.0 |
