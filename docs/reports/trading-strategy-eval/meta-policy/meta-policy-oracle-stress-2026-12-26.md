# Meta-policy oracle-bound stress breakdown — 2026-12-25

Schema `meta-policy-oracle-stress/v1`, contract `OPS-2712 phase 3 oracle bound (trading-meta-policy-chess-layer)`. Catalog `stress-episode-catalog/v1 (stress-episodes)` (frozen 2026-12-24).

Contract check: **PASS** — 0 violation(s), 16 warning(s).

- warning: $.policies.always-sector-mom12.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.always-sector-mom12.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.always-sector-mom12.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'bear-2022': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'set-2014-coup': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-regime-gate-flat.episodes: 'set-2024-25-political': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-vol-target.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-vol-target.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-dd-breaker.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-dd-breaker.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-dd-breaker.episodes: 'set-2014-coup': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-dd-breaker.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.meta-dd-breaker.episodes: 'set-2024-25-political': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)

## always-sector-mom12

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 1 | None (n=59) |
| bear-2022 | ok | -9.118 | -9.844 | 0.0 | 1 | 0.247 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=138) |
| set-2014-coup | ok | 13.777 | -3.427 | 0.0 | 4 | 0.333 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 2 | None (n=86) |
| set-2024-25-political | ok | -5.836 | -10.736 | 0.0 | 7 | 0.349 (n=283) |

## meta-regime-gate-flat

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 1 | None (n=59) |
| bear-2022 | ok | 0.0 | 0.0 | 0.0 | 1 | None (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=138) |
| set-2014-coup | ok | 0.0 | 0.0 | 0.0 | 4 | None (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 2 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | 0.0 | 7 | None (n=283) |

## meta-regime-gate-gold

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.294 | -6.757 | 100.0 | 1 | -0.029 (n=59) |
| bear-2022 | ok | 8.213 | -5.786 | 600.0 | 1 | -0.004 (n=233) |
| china-deval-2015 | ok | 4.841 | -4.886 | 400.0 | 0 | 0.008 (n=138) |
| set-2014-coup | ok | -11.673 | -12.475 | 400.0 | 4 | 0.134 (n=180) |
| set-2020-covid | ok | -4.733 | -6.944 | 200.0 | 2 | 0.154 (n=86) |
| set-2024-25-political | ok | 17.808 | -5.314 | 1000.0 | 7 | 0.004 (n=283) |

## meta-dual-momentum

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 10.855 | -11.362 | 0.0 | 1 | 0.249 (n=59) |
| bear-2022 | ok | -3.008 | -8.516 | 200.0 | 1 | -0.007 (n=233) |
| china-deval-2015 | ok | -6.17 | -10.252 | 300.0 | 0 | 0.006 (n=138) |
| set-2014-coup | ok | -4.707 | -4.707 | 400.0 | 4 | 0.033 (n=180) |
| set-2020-covid | ok | 7.462 | -11.362 | 0.0 | 2 | 0.021 (n=86) |
| set-2024-25-political | ok | 45.952 | -7.846 | 0.0 | 7 | -0.02 (n=283) |

## meta-vol-target

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 1 | None (n=59) |
| bear-2022 | ok | -9.028 | -10.091 | 78.15 | 1 | 0.245 (n=233) |
| china-deval-2015 | ok | -0.05 | -0.05 | 21.64 | 0 | 0.053 (n=138) |
| set-2014-coup | ok | 13.464 | -3.428 | 61.82 | 4 | 0.333 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 2 | None (n=86) |
| set-2024-25-political | ok | -3.606 | -8.55 | 122.56 | 7 | 0.343 (n=283) |

## meta-dd-breaker

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 1 | None (n=59) |
| bear-2022 | ok | -9.669 | -9.669 | 100.0 | 1 | 0.107 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=138) |
| set-2014-coup | ok | 0.0 | 0.0 | 0.0 | 4 | None (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 2 | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | 0.0 | 7 | None (n=283) |

## oracle

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 10.855 | -11.362 | 0.0 | 1 | 0.249 (n=59) |
| bear-2022 | ok | 29.618 | -10.069 | 800.0 | 1 | -0.024 (n=233) |
| china-deval-2015 | ok | 19.642 | -3.917 | 300.0 | 0 | -0.2 (n=138) |
| set-2014-coup | ok | 23.346 | -3.427 | 700.0 | 4 | 0.289 (n=180) |
| set-2020-covid | ok | 7.384 | -11.362 | 200.0 | 2 | 0.036 (n=86) |
| set-2024-25-political | ok | 124.292 | -5.792 | 1400.0 | 7 | 0.248 (n=283) |

## ew3

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 3.786 | -3.859 | 0.0 | 1 | 0.249 (n=59) |
| bear-2022 | ok | -1.498 | -3.648 | 0.0 | 1 | 0.123 (n=233) |
| china-deval-2015 | ok | 4.455 | -3.526 | 0.0 | 0 | -0.107 (n=138) |
| set-2014-coup | ok | 4.729 | -2.901 | 0.0 | 4 | 0.28 (n=180) |
| set-2020-covid | ok | 2.746 | -3.859 | 0.0 | 2 | 0.021 (n=86) |
| set-2024-25-political | ok | 11.785 | -2.821 | 0.0 | 7 | 0.153 (n=283) |

## always-gold

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 10.855 | -11.362 | 0.0 | 1 | 0.249 (n=59) |
| bear-2022 | ok | 4.083 | -8.516 | 0.0 | 1 | -0.009 (n=233) |
| china-deval-2015 | ok | 13.174 | -10.332 | 0.0 | 0 | -0.107 (n=138) |
| set-2014-coup | ok | 0.124 | -8.919 | 0.0 | 4 | 0.163 (n=180) |
| set-2020-covid | ok | 7.462 | -11.362 | 0.0 | 2 | 0.021 (n=86) |
| set-2024-25-political | ok | 45.952 | -7.846 | 0.0 | 7 | -0.02 (n=283) |
