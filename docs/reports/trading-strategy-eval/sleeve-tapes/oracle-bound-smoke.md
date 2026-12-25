# Meta-policy oracle-bound stress breakdown — 2026-12-25

Schema `meta-policy-oracle-stress/v1`, contract `OPS-2712 phase 3 oracle bound (trading-meta-policy-chess-layer)`. Catalog `stress-episode-catalog/v1 (stress-episodes)` (frozen 2026-12-24).

Contract check: **FAIL** — 18 violation(s), 19 warning(s).

- VIOLATION: $.policies.vi-quality-value.episodes: 'bear-2022': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.vi-quality-value.episodes: 'set-2024-25-political': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom.episodes: 'covid-2020-crash': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom.episodes: 'bear-2022': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom.episodes: 'china-deval-2015': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom.episodes: 'set-2020-covid': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom.episodes: 'set-2024-25-political': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom-sma200.episodes: 'covid-2020-crash': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom-sma200.episodes: 'bear-2022': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom-sma200.episodes: 'china-deval-2015': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom-sma200.episodes: 'set-2020-covid': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.mai-dual-mom-sma200.episodes: 'set-2024-25-political': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'covid-2020-crash': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'bear-2022': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'china-deval-2015': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'set-2014-coup': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'set-2020-covid': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- VIOLATION: $.policies.gold-thb-bh.episodes: 'set-2024-25-political': regime_flips is null — the meta-policy tape must carry a regime-label column so classifier whipsaw is countable
- warning: $.policies.sector-mom12.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.sector-mom12.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.sector-mom12.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.sector-mom12-ls.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.sector-mom12-ls.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.sector-mom12-ls.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.vi-quality-value.episodes: 'covid-2020-crash': no-coverage — tape does not span the episode window
- warning: $.policies.vi-quality-value.episodes: 'china-deval-2015': no-coverage — tape does not span the episode window
- warning: $.policies.vi-quality-value.episodes: 'set-2014-coup': no-coverage — tape does not span the episode window
- warning: $.policies.vi-quality-value.episodes: 'set-2020-covid': no-coverage — tape does not span the episode window
- warning: $.policies.mai-dual-mom.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom.episodes: 'set-2014-coup': no-coverage — tape does not span the episode window
- warning: $.policies.mai-dual-mom.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom-sma200.episodes: 'covid-2020-crash': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom-sma200.episodes: 'china-deval-2015': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom-sma200.episodes: 'set-2014-coup': no-coverage — tape does not span the episode window
- warning: $.policies.mai-dual-mom-sma200.episodes: 'set-2020-covid': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)
- warning: $.policies.mai-dual-mom-sma200.episodes: 'set-2024-25-political': bench_corr pearson null (zero variance: tape flat or benchmark constant inside window)

## sector-mom12

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=59) |
| bear-2022 | ok | -9.118 | -9.844 | 379.45 | 2 | 0.247 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=138) |
| set-2014-coup | ok | 13.777 | -3.427 | 400.56 | 3 | 0.333 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=86) |
| set-2024-25-political | ok | -5.836 | -10.736 | 436.31 | 3 | 0.349 (n=283) |

## sector-mom12-ls

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=59) |
| bear-2022 | ok | -7.204 | -9.351 | 1171.58 | 2 | 0.008 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=138) |
| set-2014-coup | ok | 2.421 | -2.73 | 732.62 | 3 | -0.024 (n=180) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | 0 | None (n=86) |
| set-2024-25-political | ok | 8.962 | -4.458 | 952.61 | 3 | -0.027 (n=283) |

## vi-quality-value

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | no-coverage | None | None | None | None | None (n=None) |
| bear-2022 | ok | -7.087 | -16.083 | 110.23 | None | 0.038 (n=118) |
| china-deval-2015 | no-coverage | None | None | None | None | None (n=None) |
| set-2014-coup | no-coverage | None | None | None | None | None (n=None) |
| set-2020-covid | no-coverage | None | None | None | None | None (n=None) |
| set-2024-25-political | ok | -0.655 | -37.102 | 327.85 | None | 0.744 (n=283) |

## mai-dual-mom

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | None | None (n=59) |
| bear-2022 | ok | 2.776 | -14.759 | 100.0 | None | 0.202 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | None | None (n=138) |
| set-2014-coup | no-coverage | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | None | None (n=86) |
| set-2024-25-political | ok | -4.848 | -5.194 | 1400.0 | None | 0.074 (n=283) |

## mai-dual-mom-sma200

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 0.0 | 0.0 | 0.0 | None | None (n=59) |
| bear-2022 | ok | 2.776 | -14.759 | 100.0 | None | 0.202 (n=233) |
| china-deval-2015 | ok | 0.0 | 0.0 | 0.0 | None | None (n=138) |
| set-2014-coup | no-coverage | None | None | None | None | None (n=None) |
| set-2020-covid | ok | 0.0 | 0.0 | 0.0 | None | None (n=86) |
| set-2024-25-political | ok | 0.0 | 0.0 | 0.0 | None | None (n=283) |

## gold-thb-bh

| episode | status | net% | maxDD% | turnover% | regime flips | bench corr |
|---|---|---|---|---|---|---|
| covid-2020-crash | ok | 10.855 | -11.362 | 0.0 | None | 0.27 (n=61) |
| bear-2022 | ok | 3.63 | -8.516 | 0.0 | None | 0.016 (n=250) |
| china-deval-2015 | ok | 13.174 | -10.332 | 0.0 | None | -0.144 (n=144) |
| set-2014-coup | ok | 0.124 | -8.919 | 0.0 | None | 0.141 (n=173) |
| set-2020-covid | ok | 7.462 | -11.362 | 0.0 | None | -0.002 (n=84) |
| set-2024-25-political | ok | 45.952 | -7.846 | 0.0 | None | 0.008 (n=274) |
