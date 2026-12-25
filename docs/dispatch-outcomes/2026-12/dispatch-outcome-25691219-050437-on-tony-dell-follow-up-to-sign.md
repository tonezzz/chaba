# Dispatch outcome — signal-geom-mai-det-basket (2026-12-19, tony-dell)

## What was done

Gate-advance test for the determinism screen's MAI survivor: recomputed
det/vg_h/vg_deg/pe/lam/lbar (+pe4 order-4, +det-vg_h rank-combined) on
MAI daily log returns with `determinism_screen.window_features()`
verbatim (W∈{126,252}, step 5d), mapped trailing percentiles to
{flat,half,long} basket exposures (tercile/quintile/flat-bottom-tercile
maps × long-high/sign-flipped × 5/21/63d rebalance horizons), and ran
them through the OPS-2562/2622 PIT small-cap basket sim with
cost-model-v2 at 0/1/2x. New script
`experiments/trading-strategy-eval/mai_det_basket.py` generalizes
`mai_ordinal_basket.simulate()` to fractional exposure.

## Result

**det survives-basket — strongest signal-geometry result to date.**
All 18 hi-direction cells survive; best `det_W126_t3_hi_h63`:
+149.9%/SR 0.79/maxDD −25.6% @1x, +138.1%/SR 0.75 @2x, turnover 2.0/yr,
OOS (last 30%) +42.7%/SR 0.90 > IS. Beats always-long (+6.3%/0.13) and
dual-mom (+18.6%/0.25); trades total return vs ord100_flat20
(+182.1%/0.80) for better OOS Sharpe, lower DD, 4x lower turnover.
Direction confirmed (hi>lo in 18/18 det cells). comb +119.3%/0.72 and
lam +89.0/0.54 also survive; vg_h/vg_deg h63-only weak; pe saturated/
weak; pe4 is an IS-only lo-direction artifact (OOS SR ≤0.13). 288
variants: 116 survives / 127 mirage / 20 cost-dead / 25 no-edge.

Deliverables: `docs/reports/edge-exhaust/mai-det-basket-2026-12-19.{md,json}`,
feature panels `mai-det-basket-2026-12-19-features-W{126,252}.csv.gz`,
`multiple-testing-2026-12-19.json` (census now 3051 variants/5856 runs).

Caveat carried into report: same-regime in-sample transfer (feature
selected on MAI = same market as basket) — recommend registering
det_W126_t3_hi_h63 and papering forward, same as ord100.

## Verify

```bash
V=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
$V experiments/trading-strategy-eval/mai_det_basket.py \
  --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
  --cost-panel ~/CascadeProjects/chaba/data/cost-model-v2 \
  --cache /tmp/mai-det-cache \
  --out /tmp/mai-det-basket-check.json
# diff /tmp/mai-det-basket-check.json vs committed JSON (timestamps differ)
```

lessons:
- Recomputing screen features via the original `window_features()` and merging against the published panel CSV gives a free bit-exact construction check (max |diff| = 0.0 here) — do it for every feature-reuse card.
- `mai_ordinal_basket.simulate()` only handles binary exposure; fractional {0,0.5,1} maps need a generalized sim that unifies exposure-flip and month-end roll into one close-of-day trade (trade at close d sets E[d+1]×EW(cohort(d+1))).
- ordpy permutation entropy is fragile to pattern order on daily returns: dx=3 saturates ~0.99, dx=4 doubles range but flips preferred direction and fails OOS — treat entropy-order variants as one fragile family.
- Slow regime features (63d rebalance, ~2x/yr turnover) dodge the cost-death that killed fast ordinal triggers (22-46x/yr); exposure-map granularity matters more than map shape for cost survival.
