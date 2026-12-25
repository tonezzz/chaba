# Meta-policy regime map v1 — frozen monthly labels

Card `trading-meta-policy-chess-layer` phase 1 (2026-12-25). Schema `meta-regime-map/v1`, id `meta-regime-map-v1` — registered in strategy-registry.json before any switching rule is scored.

## Frozen rule

```
crisis: mom1<=-0.10 | mom3<=-0.18 | (vol63>=0.40 & mom1<=-0.03) | (dd252<=-0.20 & mom3<=-0.05); elif mom6<=0 -> risk-off; elif mom12>0 & h252>=0.50 & vol63<0.35 -> risk-on; else chop
```

Labels over 2005-01-31 -> 2026-12-31 (264 month-ends): chop=93, risk-off=93, risk-on=60, crisis=18

## Episode coverage vs stress-catalog expectations

| episode | expected | observed | missing |
|---|---|---|---|
| covid-2020-crash | crisis,risk-off | crisis | risk-off |
| bear-2022 | chop,risk-off | chop,risk-off | — |
| china-deval-2015 | chop,crisis,risk-off | risk-off | chop,crisis |
| set-2014-coup | chop,risk-off,risk-on | chop,crisis,risk-off | risk-on |
| set-2020-covid | crisis,risk-off | crisis,risk-off | — |
| set-2024-25-political | chop,crisis,risk-off | chop,crisis,risk-off | — |
