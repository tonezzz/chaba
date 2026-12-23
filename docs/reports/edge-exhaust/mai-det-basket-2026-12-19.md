# MAI determinism features -> PIT small-cap basket — edge-exhaust eval

Card: `signal-geom-mai-det-basket` · Date: 2026-12-19
Machine-readable artifact: `mai-det-basket-2026-12-19.json`
Feature panels: `mai-det-basket-2026-12-19-features-W{126,252}.csv.gz`
Code: `experiments/trading-strategy-eval/mai_det_basket.py`
Data: `data/mai.csv` + `data/set_pit_stocks_tr/` (TR build
2026-12-15) + `data/set_constituents_pit.csv` +
`data/cost-model-v2/cost_panel.pkl` — all gitignored/local, read from
the tony-dell exec checkout `~/CascadeProjects/chaba/experiments/
gold-thb-usd-causality`. Sim window **2016-01-04→2026-12-17**
(OPS-2562 window), basket = PIT SET100−SET50 EW, BoP month-end
membership, liveness ≤45d, turnover ≥25M THB/day median-252,
min/med/max eligible = 37/48/50 names over 132 month-ends — identical
to `mai-ordinal-basket-2026-12-15.md`.

Follow-up to `determinism-screen-2026-12-15.md` (MED-2575): the screen
found RQA determinism predicts MAI 63d returns (IC +0.21/+0.22,
t≈3, all regimes). This card asks whether that index-level edge
survives the tradable mapping — PIT small-cap basket + per-name
costs — the same trap that killed MAI dual-mom's index numbers.

## Headline verdicts

| feature (best hi-dir variant @1x) | net ret / SR / maxDD | @2x ret/SR | OOS ret/SR | verdict |
|---|---|---|---|---|
| **det W126 t3 h63** | **+149.9% / 0.79 / −25.6%** | +138.1% / 0.75 | **+42.7% / 0.90** | **survives-basket** |
| comb(det+vg_h) W252 t3 h63 | +119.3% / 0.72 / −16.8% | +112.0% / 0.69 | +29.1% / 0.66 | survives-basket |
| vg_h W252 fb h63 | +104.6% / 0.58 / −26.0% | +96.3% / 0.55 | +20.4% / 0.54 | survives (h63 only) |
| lam W252 fb h63 | +89.0% / 0.54 / −37.2% | +81.6% / 0.51 | +53.1% / 0.97 | survives-basket |
| vg_deg W252 fb h63 | +58.8% / 0.36 / −56.1% | +52.4% / 0.33 | +25.0% / 0.58 | weak survives |
| pe W126 fb h63 | +55.1% / 0.34 / −44.7% | +47.5% / 0.31 | +8.9% / 0.24 | weak / measurement-limited |
| lbar W252 t3 h63 | +48.0% / 0.40 / −21.9% | +41.4% / 0.36 | +10.3% / 0.31 | weak survives |
| pe4 (order-4) | best hi negative | — | — | **IS-artifact (lo-dir, OOS fails)** |

vs benchmarks @1x cost (same basket, same window):
always-long **+6.3% / SR 0.13 / maxDD −58.8%**;
MAI dual-mom→basket **+18.6% / SR 0.25 / maxDD −20.1%**;
ord100-flat **+182.1% / SR 0.80 / maxDD −31.4%** (still the best
total-return rule, turnover 7.5/yr).

The det basket variant is the **best risk-adjusted signal-geometry
result to date**: +150%/SR 0.79 at 1x, still +138%/SR 0.75 at 2x
stress (cost drag only ~5–10pp because turnover is 2.0/yr vs ord100's
7.5), maxDD −25.6% vs ord100's −31.4%, and its OOS holdout
(+42.7%/SR 0.90) is *stronger* than its IS half (+75.1%/SR 0.74) —
whereas ord100's OOS is +15.6%/SR 0.38. It does not beat ord100 on
total return, but it beats it on Sharpe-OOS, drawdown, and cost
robustness.

## 1. Method

- **Features**: `determinism_screen.window_features()` called
  verbatim — ordpy `pe` (dx=3, normalized), pyunicorn RQA
  `det/lam/lbar` (euclidean, normalize, dim=3, tau=1,
  recurrence_rate=0.1, l_min=v_min=2), `vg_h/vg_g/vg_deg`
  (VisibilityGraph on log prices, OLS power-law degree exponent,
  H=(3−γ)/2). Windows W∈{126,252}, step 5 trading days on MAI daily
  log returns/close — **construction check vs the published screen
  panel: max |Δ| = 0.0 on every feature, both windows** (1,157 +
  1,132 joined eval rows). Added `pe4` = ordpy permutation entropy
  dx=4 as the order-4 resolution variant.
- **Signal**: trailing percentile of each feature over its own last
  150 eval observations (~3y, min 60) → exposure map on the basket:
  `t3` tercile → {0, 0.5, 1.0}, `q5` quintile → {0, 0.5, 1.0} (bottom/
  top quintile flat/long), `fb` flat-when-bottom-tercile → {0, 1.0}.
  Directions: `hi` = long-when-high (primary — screen det ret63 IC
  was POSITIVE) and `lo` = sign-flipped. Combined `comb` =
  rank-average of det+vg_h percentiles (their pct-scale Spearman ρ is
  only 0.04–0.10 — near-orthogonal on this transform).
- **Rebalance horizons** H∈{5,21,63} trading days = minimum spacing
  between exposure decisions (H=5 ≈ the feature cadence, i.e. the
  finest the screen's 5d sampling allows; "daily" is not meaningful
  at step-5). A decision at eval t earns from the next trading day.
- **Sim**: `mai_det_basket.simulate()` — `mai_ordinal_basket`
  machinery generalized to fractional exposure E∈[0,1]: trades at
  close of day d set E[d+1]×EW(cohort) only when exposure changed or
  a month-end roll is due; weights drift between trades. Costs =
  cost-model-v2 per-name bps/side at scales 0/1/2.
- **Scale**: 8 signals × 2 windows × 3 maps × 2 directions × 3
  horizons = **288 basket variants** + MAI-index gross references +
  3 benchmarks; IS = first 70% of sim days, OOS = last 30%
  (~2023-07→2026-12).

## 2. Benchmarks (reproduced)

| strategy | cost | total ret | CAGR | Sharpe | maxDD | turnover/yr | exposure | OOS ret/SR |
|---|---|---|---|---|---|---|---|---|
| always_long | 1x | +6.3% | +0.5% | 0.13 | −58.8% | 0.98 | 100% | −15.8 / −0.17 |
| dual_mom | 1x | +18.6% | +1.6% | 0.25 | −20.1% | 10.07 | 25.6% | −5.8 / −0.84 |
| ord100_flat20 | 1x | +182.1% | +9.9% | 0.80 | −31.4% | 7.53 | 54.2% | +15.6 / 0.38 |
| ord100_flat20 | 2x | +135.8% | +8.2% | 0.68 | — | 7.53 | 54.2% | — |

(dual_mom +18.6%/0.25 and ord100 +182.1%/0.80 match the
mai-ordinal-basket-2026-12-15 published numbers to the decimal.)

## 3. Results — top variants @1x cost

| variant | gross ret/SR | net 1x ret/SR | net 2x ret/SR | maxDD | to/yr | expo | OOS ret/SR | idx ret/SR |
|---|---|---|---|---|---|---|---|---|
| det_W126_t3_hi_h63 | +162.3 / 0.83 | **+149.9 / 0.79** | +138.1 / 0.75 | −25.6 | 2.04 | 56.1% | +42.7 / 0.90 | +10.9 / 0.15 |
| det_W126_t3_hi_h21 | +168.2 / 0.82 | +146.2 / 0.76 | +126.0 / 0.69 | −30.9 | 3.61 | 52.1% | +37.3 / 0.78 | +18.9 / 0.21 |
| det_W252_t3_hi_h63 | +119.5 / 0.67 | +111.8 / 0.64 | +104.3 / 0.62 | −24.6 | 1.51 | 50.5% | +39.2 / 0.72 | +6.3 / 0.11 |
| det_W252_fb_hi_h63 | +128.2 / 0.63 | +118.3 / 0.60 | +108.9 / 0.57 | −31.0 | 1.86 | 62.7% | +46.3 / 0.77 | −15.2 / −0.07 |
| comb_W252_t3_hi_h63 | +126.9 / 0.75 | +119.3 / 0.72 | +112.0 / 0.69 | −16.8 | 1.41 | 49.3% | +29.1 / 0.66 | +22.8 / 0.25 |
| comb_W126_t3_hi_h63 | +95.5 / 0.73 | +87.4 / 0.69 | +79.5 / 0.64 | −20.7 | 1.78 | 47.6% | +24.4 / 0.76 | −5.1 / −0.01 |
| lam_W252_fb_hi_h63 | +96.7 / 0.57 | +89.0 / 0.54 | +81.6 / 0.51 | −37.2 | 1.64 | 57.8% | +53.1 / 0.97 | −20.4 / −0.15 |
| vg_h_W252_fb_hi_h63 | +113.2 / 0.61 | +104.6 / 0.58 | +96.3 / 0.55 | −26.0 | 1.66 | 58.5% | +20.4 / 0.54 | +1.8 / 0.09 |
| vg_deg_W252_fb_hi_h63 | +65.5 / 0.38 | +58.8 / 0.36 | +52.4 / 0.33 | −56.1 | 1.69 | 63.4% | +25.0 / 0.58 | −19.6 / −0.08 |
| lbar_W252_t3_hi_h63 | +54.9 / 0.44 | +48.0 / 0.40 | +41.4 / 0.36 | −21.9 | 1.92 | 45.2% | +10.3 / 0.31 | −18.0 / −0.15 |
| pe_W126_fb_hi_h63 | +63.2 / 0.37 | +55.1 / 0.34 | +47.5 / 0.31 | −44.7 | 2.10 | 62.7% | +8.9 / 0.24 | +0.4 / 0.07 |

(pe4 omitted — its best hi-direction cell is negative; see §5.)

**det survives in all 18 hi-direction cells** (2 windows × 3 maps ×
3 horizons) — no fragile single-point result. Performance is
monotone in horizon: h63 > h21 > h5, matching the screen's ret63
target. Slower rebalancing also means the edge is nearly
cost-insensitive (1x→2x costs ~12pp vs ord100's ~46pp).

## 4. Per-feature × horizon verdicts (best hi-dir cell @1x)

| feature | h5 | h21 | h63 | read |
|---|---|---|---|---|
| det | survives (+83.5/0.51) | survives (+146.2/0.76) | **survives (+149.9/0.79)** | strongest, all cells |
| comb | survives (+43.3/0.35) | survives (+81.8/0.56) | survives (+119.3/0.72) | good, dilutes det slightly |
| lam | survives (+83.9/0.61) | survives (+67.0/0.49) | survives (+70.1/0.55) | real but ρ~0.5 w/ det |
| lbar | weak (+45.4/0.37) | survives (+62.0/0.46) | weak (+48.0/0.40) | mirrors det, weaker |
| vg_h | mirage (+0.1/0.08) | weak (+24.1/0.24) | survives (+104.6/0.58) | h63-only, fb map |
| vg_deg | mirage (+9.5/0.13) | weak (+30.8/0.30) | weak (+58.8/0.36) | weaker than vg_h |
| pe | weak (+2.5/0.09) | weak (+25.5/0.21) | weak (+55.1/0.34) | saturated (below) |
| pe4 | IS-artifact | IS-artifact | IS-artifact | lo-dir only, OOS fails |

Verdict tally over all 288 cells: **116 survives-basket,
127 index-only-mirage, 20 cost-dead, 25 no-edge**. The mirage/no-edge
cells are dominated by `lo` (sign-flipped) variants — i.e. the wrong
direction loses on both index and basket, as it should.

## 5. Artifact & robustness checks

- **Direction is real, not an artifact**: for `det`, hi beats lo in
  **18/18 cells** (mean Δ net-SR +0.96, min +0.62); `comb` 18/18;
  `lam`/`lbar` mostly hi. The screen's positive ret63 IC sign
  transfers correctly to the basket.
- **OOS holdout**: 85/116 survives have positive OOS net return, 69
  have OOS SR > 0.2. The det/lam/comb/vg_deg h63 cluster is the
  strongest OOS group (OOS SR 0.5–0.97). **pe4 is the exception**:
  all 16 of its "survives" are lo-direction with OOS SR ≤ 0.13
  (mostly negative, down to −1.06) — an in-sample artifact of the
  order-4 transform, not a signal.
- **pe saturation confirmed**: pe (dx=3) ranges 0.961–0.9999
  (std 0.004–0.006) — the screen's caveat holds; its basket results
  are weak/mirage anyway. pe4 doubles the dynamic range (std
  0.007–0.011) but flips preferred direction and fails OOS — the
  entropy family is measurement-fragile on daily returns at both
  orders tested.
- **Index reference is NOT a mirage in reverse either**: the det
  basket winner earns +150% on the basket but only +10.9%/SR 0.15 on
  the MAI index itself (gross). The feature times the small-cap
  basket *better* than the index — consistent with the basket having
  more diversifiable vol for a regime feature to time. (MAI
  buy-hold is −60.6% over the window, so even modest index timing
  "beats" it; the basket result is the meaningful one.)
- **comb score**: rank-averaging det+vg_h pct helps vs vg_h alone
  (+119%/0.72 vs +105%/0.58) but *dilutes* pure det (+150%/0.79) —
  vg_h's weaker cells drag the average. On the pct transform the two
  are nearly uncorrelated (ρ 0.04–0.10), so the dilution is a
  weighting effect, not redundancy.

## 6. Verdicts & caveats

- **det (RQA determinism) — survives-basket, strongest
  signal-geometry result yet.** All 18 hi-direction cells survive;
  best `det_W126_t3_hi_h63` +149.9%/SR 0.79 @1x, +138.1%/SR 0.75 @2x,
  maxDD −25.6%, turnover 2.0/yr, OOS +42.7%/SR 0.90 (OOS > IS).
  Beats always-long and dual-mom decisively; trades total return vs
  ord100_flat20 for much better Sharpe-OOS, lower DD, and 4× lower
  turnover. **Caveat: same-regime in-sample transfer** — the feature
  was selected on MAI, which is the same Thai small-cap market the
  basket holds (identical caveat class as ord100). Do not crown it;
  register and paper it forward.
- **comb — survives-basket** as a diversified variant
  (+119%/0.72, lowest maxDD −16.8% of the top group).
- **lam — survives-basket** but ρ~0.4–0.6 with det (screen) → likely
  the same underlying phenomenon; not independent confirmation.
- **lbar — weak survives** (mirrors det, ρ 0.4–0.67).
- **vg_h / vg_deg — h63-only weak survives**; h5/h21 mostly
  index-only mirage. Consistent with the screen's "PASS-leaning"
  grade — real but second-tier to det.
- **pe — weak / measurement-limited** (saturated dx=3; dx=4 flips
  direction and fails OOS → IS artifact).
- **cost-dead** is rare (20/288 cells, mostly lbar/comb fast
  horizons): the {0,0.5,1} exposure maps at ≥5d decision spacing
  keep turnover low enough that costs rarely kill a real edge — the
  OPS-2622 ordinal-run death was a 22–46×/yr turnover problem this
  signal family doesn't have.
- Multiple-testing: 288 cells screened; the det cluster survives on
  cross-window × cross-map × cross-horizon × direction-consistency,
  not single cells — same standard the screen used.

## Reproduce

```bash
# on tony-dell; needs the exec checkout's gitignored data + venv
V=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
$V experiments/trading-strategy-eval/mai_det_basket.py \
    --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
    --cost-panel ~/CascadeProjects/chaba/data/cost-model-v2 \
    --cache /tmp/mai-det-cache \
    --out docs/reports/edge-exhaust/mai-det-basket-2026-12-19.json
# ~2 min: feature panels are cached under --cache as
# mai-det-features-W<w>.csv.gz (committed copies in this dir)
```
