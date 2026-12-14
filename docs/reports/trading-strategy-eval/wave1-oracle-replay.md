# Wave 1 Oracle replay — first postprocessor output

Generated: `2026-12-14T12:38:56+00:00`

Pure-hindsight Oracle is an upper-bound teacher, never a live signal. Basket rows are canonical closed economic-position episodes: positions stay open across rebalances while the same ticker remains selected. Medians are shown because capture ratios are skewed when actual returns cross zero.

| strategy | episodes | actual median % | oracle median % | capture median % | regret median pp | constrained capture median % |
|---|---|---|---|---|---|---|
| mai-dual-momentum | 54 | -0.1 | 0.2 | 100.0 | 0.0 | 100.0 |
| neglect-liquidity | 58 | 9.73 | 58.5 | 23.23 | 33.13 | 85.03 |
| liquidity-gated-momentum | 0 | None | None | None | None | None |

Basket aggregate rows use the primary SET100 lane only; SET50 sensitivity aggregates are nested in `wave1-oracle-replay.json` so overlapping sensitivity positions do not double-count in the headline medians.

See `wave1-oracle-replay.json` for aggregate detail and `wave1-oracle-episodes.csv` for every episode.
