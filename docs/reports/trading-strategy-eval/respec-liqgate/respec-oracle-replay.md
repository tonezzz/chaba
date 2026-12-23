# Liquidity-gate re-spec — mom6 variants under canonical basket-Oracle

Generated: `2026-12-14T09:38:45+00:00` — card `liq-momentum-demote-or-respec`

Only the liquidity gate varies; engine, costs, universe and window are
identical to the canonical Wave-1 basket lane. `mom6-liq50m` reproduces
the registered `liquidity-gated-momentum` definition (capture -20.66%
on 363 episodes is the merge-time canonical figure; small drift is
possible if source data moved since e630f9ee48f).

| variant | gate | episodes | actual med % | oracle med % | capture med % | capture mean % | set50 cap med % |
|---|---|---|---|---|---|---|---|
| mom6-ungated | none | 348 | -1.72 | 14.48 | -13.41 | -47.66 | -12.99 |
| mom6-liq10m | >= 10M | 356 | -2.1 | 13.58 | -14.52 | -49.72 | -13.14 |
| mom6-liq20m | >= 20M | 358 | -2.44 | 13.17 | -15.25 | -54.65 | -12.76 |
| mom6-liq50m | >= 50M | 363 | -2.39 | 13.05 | -20.66 | -52.96 | -12.99 |
| mom6-liq100m | >= 100M | 335 | -1.3 | 13.24 | -11.6 | -48.78 | -4.59 |
| mom6-liq200m | >= 200M | 312 | -1.32 | 12.12 | -13.13 | -59.39 | -21.96 |
| mom6-liqrel-q25 | >= q25 cross-sec | 351 | -1.37 | 12.5 | -13.56 | -52.61 | -21.96 |

Caveat: current-constituent universe (survivorship bias) — compare
variants against each other, not absolute levels.
