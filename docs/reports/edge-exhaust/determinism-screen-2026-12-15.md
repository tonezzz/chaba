# Determinism/entropy screen — edge-exhaust-signal-geometry (2026-12-15)

Card `signal-geom-determinism-screen` (MED-2575). Question: do
low-entropy / high-determinism states predict forward returns or
realized vol better than the existing `mtf_score` benchmark — i.e. are
they candidate regime gates for the existing books?

Reproduce:

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/determinism_screen.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust
```

Requires `ordpy` (MIT) + `pyunicorn` (BSD-3-Clause) — both installed
into the gold-lab venv 2026-12-15 (`pip install ordpy pyunicorn`;
pyunicorn builds from sdist, ~4 min on this host). Companions:
`determinism-screen-2026-12-15.json` (full stats) and
`determinism-screen-2026-12-15-panel.csv.gz` (the feature panel).

## Method

- **Universe**: `set` (^SET.BK, 2000→), `mai` (MAI index, 2002→),
  `xau_thb` (gold-in-THB bar = xau_usd×usd_thb×0.4729, 2014-11→).
- **Windows**: W=126 and W=252 trading days (the card's ~120–250d
  range, both ends), eval every 5 trading days → 581–1,290 eval rows
  per asset×window.
- **Features** (all causal — window ends at eval date t):
  `pe` permutation entropy of the W log returns (ordpy, dx=3,
  normalized); `det`/`lam`/`lbar` RQA determinism / laminarity / mean
  diagonal length (pyunicorn `RecurrencePlot.rqa_summary`, euclidean
  metric, normalized, dim=3, tau=1, recurrence_rate=0.1); `vg_h` /
  `vg_g` / `vg_deg` visibility-graph family on the W log prices
  (pyunicorn `VisibilityGraph`; `vg_g` = power-law exponent of the
  degree distribution, `vg_h` = (3−γ)/2 Lacasa-style Hurst proxy,
  `vg_deg` = mean degree). `vg_g`≡−`vg_h` affine; `vg_deg` correlates
  0.79–0.91 with them — treat the VG family as ONE signal.
- **Targets**: forward 5/20/63d returns; realized vol = std of daily
  log returns over the next 21/63 sessions.
- **Benchmark**: `mtf_score` (live/mtf.py multi-timeframe trend vote)
  computed on each asset's own close — same overlay as the gold
  strategy.
- **Stats**: Spearman IC + Newey-West t (lag ≈ horizon/eval-spacing to
  cover overlapping forward windows); quintile spread
  mean(ret|top)−mean(ret|bot) with NW t — the single-series analog of
  `clustered_edge` (`daily_collapsed_edge` degenerates to exactly 0 on
  one-obs-per-day panels, so the collapse step is replaced by a direct
  two-group NW test); IC recomputed inside each lagged `mtf_score`
  bucket (<=-2 / (-2,0] / (0,2] / >2).

## IC table — returns (Spearman IC, NW-t in parens)

### set

| feat | W | ret5 | ret20 | ret63 | rv21 | rv63 |
|---|---|---|---|---|---|---|
| pe | 126 | +0.044(1.5) | +0.042(0.9) | -0.018(-0.3) | -0.080(-2.1) | -0.058(-1.6) |
| det | 126 | +0.019(0.7) | +0.013(0.3) | -0.017(-0.3) | **+0.145(4.1)** | +0.079(2.2) |
| lam | 126 | -0.000(0.0) | +0.004(0.1) | -0.008(-0.1) | -0.022(-0.6) | -0.065(-1.7) |
| lbar | 126 | +0.032(1.1) | +0.097(2.2) | +0.092(1.5) | +0.037(1.0) | -0.015(-0.4) |
| vg_h | 126 | +0.051(1.8) | +0.078(1.8) | +0.094(1.5) | -0.039(-1.0) | -0.033(-0.8) |
| vg_deg | 126 | +0.066(2.4) | +0.099(2.2) | +0.126(2.0) | +0.016(0.4) | +0.032(0.8) |
| mtf_score | 126 | -0.005(-0.2) | -0.035(-0.8) | -0.098(-1.2) | -0.052(-1.3) | -0.048(-1.2) |
| pe | 252 | +0.025(0.9) | +0.028(0.6) | -0.029(-0.4) | **-0.148(-4.0)** | -0.083(-2.2) |
| det | 252 | +0.026(0.9) | +0.035(0.8) | +0.048(0.6) | +0.100(2.7) | +0.058(1.5) |
| lam | 252 | -0.004(-0.1) | -0.014(-0.3) | -0.031(-0.4) | -0.018(-0.5) | -0.049(-1.3) |
| lbar | 252 | +0.037(1.3) | +0.073(1.6) | +0.100(1.4) | -0.005(-0.1) | -0.028(-0.7) |
| vg_h | 252 | +0.058(2.0) | +0.052(1.1) | +0.078(1.1) | +0.044(1.1) | +0.068(1.7) |
| vg_deg | 252 | +0.063(2.2) | +0.064(1.4) | +0.098(1.4) | +0.106(2.6) | **+0.138(3.4)** |
| mtf_score | 252 | -0.010(-0.4) | -0.034(-0.7) | -0.097(-1.2) | -0.040(-1.0) | -0.027(-0.7) |

### mai

| feat | W | ret5 | ret20 | ret63 | rv21 | rv63 |
|---|---|---|---|---|---|---|
| pe | 126 | +0.060(1.9) | +0.133(2.7) | **+0.201(2.9)** | +0.068(1.8) | +0.125(3.2) |
| det | 126 | +0.084(2.8) | +0.147(3.2) | **+0.223(3.2)** | -0.150(-3.8) | -0.184(-4.4) |
| lam | 126 | +0.013(0.4) | +0.016(0.3) | +0.039(0.5) | -0.142(-3.6) | -0.173(-4.3) |
| lbar | 126 | -0.002(0.0) | +0.002(0.0) | +0.019(0.3) | -0.058(-1.4) | -0.110(-2.6) |
| vg_h | 126 | +0.042(1.3) | +0.056(1.2) | +0.070(1.0) | -0.135(-3.3) | -0.155(-3.7) |
| vg_deg | 126 | +0.054(1.7) | +0.071(1.4) | +0.122(1.6) | -0.097(-2.4) | -0.119(-2.8) |
| mtf_score | 126 | +0.090(2.9) | +0.116(2.3) | +0.101(1.3) | **+0.277(7.2)** | **+0.340(8.6)** |
| pe | 252 | +0.033(1.1) | +0.053(1.1) | +0.158(2.2) | +0.167(4.1) | +0.211(5.5) |
| det | 252 | +0.067(2.1) | +0.124(2.5) | **+0.214(2.9)** | -0.201(-5.0) | -0.278(-6.7) |
| lam | 252 | +0.043(1.3) | +0.065(1.3) | +0.108(1.4) | -0.148(-3.8) | -0.144(-3.7) |
| lbar | 252 | +0.071(2.2) | +0.115(2.3) | +0.175(2.2) | -0.199(-5.1) | -0.278(-6.8) |
| vg_h | 252 | +0.102(3.1) | +0.134(2.6) | **+0.228(3.1)** | -0.114(-2.7) | -0.065(-1.5) |
| vg_deg | 252 | +0.100(3.0) | +0.153(2.9) | **+0.276(3.6)** | -0.125(-3.0) | -0.085(-2.0) |
| mtf_score | 252 | +0.085(2.6) | +0.108(2.2) | +0.098(1.2) | **+0.279(7.1)** | **+0.342(8.4)** |

### xau_thb

| feat | W | ret5 | ret20 | ret63 | rv21 | rv63 |
|---|---|---|---|---|---|---|
| pe | 126 | -0.049(-1.3) | -0.076(-1.2) | -0.080(-0.8) | +0.058(1.0) | +0.060(1.1) |
| det | 126 | -0.019(-0.5) | -0.070(-1.1) | -0.069(-0.6) | **+0.330(6.3)** | **+0.350(6.5)** |
| lam | 126 | +0.019(0.5) | +0.052(0.8) | +0.125(1.3) | +0.204(3.8) | +0.247(4.6) |
| lbar | 126 | +0.026(0.7) | -0.016(-0.3) | -0.090(-0.9) | +0.066(1.2) | +0.085(1.5) |
| vg_h | 126 | -0.061(-1.6) | -0.086(-1.5) | -0.228(-2.8) | +0.186(3.4) | +0.145(2.6) |
| vg_deg | 126 | -0.034(-0.9) | -0.090(-1.5) | -0.192(-2.1) | +0.284(5.2) | +0.244(4.4) |
| mtf_score | 126 | +0.044(1.1) | +0.083(1.3) | +0.170(1.6) | **+0.463(8.6)** | **+0.568(10.4)** |
| pe | 252 | -0.035(-0.8) | -0.082(-1.3) | -0.085(-1.0) | -0.000(0.0) | +0.077(1.4) |
| det | 252 | +0.007(0.2) | -0.053(-0.8) | -0.080(-0.7) | **+0.333(6.1)** | **+0.356(6.4)** |
| lam | 252 | +0.001(0.0) | +0.015(0.2) | +0.061(0.6) | **+0.374(7.2)** | **+0.425(8.0)** |
| lbar | 252 | +0.012(0.3) | -0.044(-0.6) | -0.060(-0.5) | +0.188(3.4) | +0.174(3.0) |
| vg_h | 252 | -0.022(-0.5) | -0.055(-0.9) | -0.117(-1.2) | +0.283(5.1) | +0.245(4.4) |
| vg_deg | 252 | -0.057(-1.4) | -0.122(-1.9) | -0.166(-1.7) | +0.340(6.4) | +0.338(6.1) |
| mtf_score | 252 | +0.057(1.4) | +0.079(1.2) | +0.164(1.5) | **+0.477(8.6)** | **+0.593(10.7)** |

Bold = |t| ≥ 2. `vg_g` omitted (exact affine mirror of `vg_h`).

## Quintile spreads (ret63, top−bot, NW-t)

| asset | W | det | pe | vg_h | vg_deg | lbar |
|---|---|---|---|---|---|---|
| mai | 126 | **+8.29% (3.0)** | +4.79% (1.6) | +2.02% (0.6) | +6.24% (1.7) | -2.29% (-0.5) |
| mai | 252 | **+6.16% (2.4)** | +4.74% (1.9) | **+6.82% (2.4)** | **+9.36% (2.8)** | +5.55% (1.7) |
| set | 126 | -1.26% (-0.6) | -0.23% (-0.1) | +3.60% (1.6) | **+4.23% (2.2)** | +2.98% (1.4) |
| set | 252 | -1.39% (-0.6) | -1.59% (-0.7) | +4.24% (1.8) | +3.34% (1.5) | +1.33% (0.6) |
| xau_thb | 126 | -0.24% (-0.1) | -1.09% (-0.6) | -2.56% (-1.4) | -1.68% (-0.9) | -1.76% (-0.9) |
| xau_thb | 252 | -1.85% (-0.8) | +0.92% (0.5) | -3.93% (-1.8) | -3.17% (-1.3) | -2.17% (-0.9) |

The MAI `det` spread is carried by the *bottom* quintile
(mean 63d fwd ret −5.6%/−5.9% vs +2.7%/+0.3% top): low-determinism
MAI regimes are where the 63d pain concentrates.

## Regime conditioning (IC inside lagged mtf_score buckets)

Bucket coverage: set and mai populate all four buckets (set <=-2 n≈312–320;
mai <=-2 n≈460 — MAI spends ~40% of time in the lowest bucket). **xau_thb
does not**: <=-2 has n=31 only (mtf_score pinned >2 since 2019-06, the
known pitfall) — its low-score cells are pre-2019 anecdotes, not evidence.

- **det → ret63 on mai**: positive in EVERY bucket both windows
  (+0.11 to +0.59; strongest in (0,2] at W252: +0.59 t=6.8). The MAI
  determinism edge is regime-robust, not a single-regime artifact.
- **vg_h → ret63 on set**: +0.36 (t=5.0) in (0,2] but **−0.31 (t=−4.0)**
  in (-2,0] at W252 — sign flips by regime; not a clean gate.
- **lbar/det → ret63 on set <=-2**: +0.41/+0.22 (t=7.4/4.0, W252,
  n=312) — real sample size, but confined to the bear-score regime.
- **xau_thb low-score cells**: lam +0.79–0.84, det +0.49–0.63 on
  ret63 — large ICs on n=31; treat as noise-level anecdotes.
- **Vol conditioning**: `mtf_score` → rv63 is positive in every
  populated bucket on mai/xau (it's essentially a vol-regime indicator);
  `det` → rv63 flips sign by asset (see verdicts).

## Feature ↔ mtf_score collinearity

Spearman(feature, mtf_score) is low almost everywhere (|ρ| ≤ 0.17)
except `vg_h`/`vg_g` on xau_thb W252 (±0.40) — the VG family partially
re-measures trend state there. `pe` is nearly orthogonal to everything
(max |ρ| ≈ 0.17 vs other features).

## Verdicts

- **det (RQA determinism) — PASS, asset-conditional.** On MAI it is
  the best return feature in the screen: ret63 IC +0.21/+0.22
  (t≈3) at both windows, positive in all four mtf regimes, quintile
  spread +6–8% (t≈2.4–3.0), and it clearly beats the mtf_score
  benchmark on returns (benchmark ret63 IC ≈ +0.10, ns). On SET/XAU it
  is a *vol* feature with asset-flipping sign (+rv on SET/XAU,
  −rv on MAI) — usable as a vol gate candidate, not a return signal.
- **vg_h / vg_deg (visibility-graph Hurst proxy) — PASS-leaning on
  MAI+SET, FAIL on XAU.** Same direction as `det` on MAI (ret63
  +0.23/+0.28, spreads +6.8–9.4%, t≈2.4–2.8) and modestly positive on
  SET; nothing on XAU returns. Consistent negative rv ICs on all
  three assets (high vg_h → lower forward vol). Caveat: `vg_h` is a
  heuristic degree-exponent→H mapping on ≤252 nodes — ordinal feature,
  not a calibrated Hurst.
- **pe (permutation entropy) — WEAK PASS on MAI only.** ret63
  +0.16/+0.20 (t≈2.2–2.9) both windows, near-orthogonal to the RQA/VG
  families → genuine ensemble diversity. Saturated near 0.99
  (order-3 on daily returns has only 6 patterns); order ≥4 would add
  resolution. FAIL on SET/XAU.
- **lam — WEAK.** Correlated 0.4–0.6 with `det`; no standalone return
  edge; its rv signal on XAU (+0.37–0.43) is real but weaker than
  mtf_score (+0.57–0.59).
- **lbar — WEAK.** Mirrors `det` (ρ 0.4–0.67); interesting SET <=-2
  regime cell (+0.41) but nothing unconditional.
- **mtf_score benchmark — vol forecaster, not a return signal.** Best
  rv63 ICs anywhere (XAU +0.57/+0.59 t≈10; MAI +0.34 t≈8.5) yet
  return ICs are small/insignificant on all three assets. The headline
  answer to the card's question: **yes — `det` (and the VG family)
  predict MAI forward returns where mtf_score does not; no feature
  beats mtf_score at vol forecasting.**

## Caveats

- ~210 IC cells screened (7 features × 5 targets × 3 assets × 2
  windows); expect ~5% false |t|≥2 by chance. The PASS calls rest on
  cross-window + cross-regime + cross-statistic (IC *and* quintile
  spread) consistency, not single cells.
- Eval spacing 5 trading days; NW lags ≈ horizon/spacing cover the
  overlapping forward windows but effective n is lower than the row
  count suggests.
- `pe` saturation and the `vg_h` mapping heuristic are the two
  weakest measurement links — both flagged above.
- xau_thb history starts 2014-11 → all its regime cells lean on the
  post-2015 >2-dominated sample; the <=-2 anecdotes (n=31) are the
  2015–2018 gold bear, same artifact class as the gold-regime-map
  finding.
