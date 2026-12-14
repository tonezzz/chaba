# Wave 1 Oracle replay — first postprocessor output

Generated: `2026-12-14T08:18:17+00:00`

Pure-hindsight Oracle is an upper-bound teacher, never a live signal. Basket rows are canonical closed economic-position episodes: positions stay open across rebalances while the same ticker remains selected. Medians are shown because capture ratios are skewed when actual returns cross zero.

| strategy | episodes | actual median % | oracle median % | capture median % | regret median pp | constrained capture median % |
|---|---|---|---|---|---|---|
| mai-dual-momentum | 54 | -0.1 | 0.2 | 100.0 | 0.0 | 100.0 |
| neglect-liquidity | 59 | 10.78 | 59.52 | 24.02 | 32.18 | 86.56 |
| liquidity-gated-momentum | 363 | -2.39 | 13.05 | -20.66 | 14.88 | 61.27 |

Basket aggregate rows use the primary SET100 lane only; SET50 sensitivity aggregates are nested in `wave1-oracle-replay.json` so overlapping sensitivity positions do not double-count in the headline medians.

See `wave1-oracle-replay.json` for aggregate detail and `wave1-oracle-episodes.csv` for every episode.
