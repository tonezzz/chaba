# Volatility-preserving surrogate null — Lyapunov follow-up

Card `lyapunov-follow-up-volatility-preserving-5245b1` (OPS-2629),
program edge-exhaust-signal-geometry. Follow-up to
`signal-geom-lyapunov` (OPS-2580): phase-randomized surrogates cannot
separate chaos from volatility clustering; this rerun uses
volatility-preserving nulls.

Script: `experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py`.
Surrogates: aaft, garch, ewma, signflip (nsurr=19/window).
Data: same panels as lyapunov-2026-12-15 (SET/MAI/XAU-THB daily
log returns, 500d windows step 63d, z-scored per window).

## Method

- **aaft** — Theiler (1992) amplitude-adjusted Fourier transform:
  rank-Gaussianize, phase-randomize, rank-match back. Exact marginal,
  approximate spectrum, partial volatility clustering.
- **garch** — GARCH(1,1)-Normal fit via `arch`; surrogate =
  fitted sigma_t x bootstrap-resampled standardized residuals.
  Parametric vol path; under-fits long-memory clustering on
  real returns (see vol stats below).
- **ewma** — EWMA (RiskMetrics lambda=0.97) vol residual bootstrap:
  sigma_t tracks realized vol; resampled standardized residuals
  destroy serial dependence. Still under-preserves clustering
  because squared residuals are themselves autocorrelated.
- **signflip** — random-sign surrogate: keeps |r_t| exactly
  (hence r_t^2 and ALL volatility clustering), randomizes
  signs. Airtight 'no structure beyond |r|' null; destroys
  odd-order dependence (leverage, momentum).
- Statistics: Rosenstein lambda + GP D2 per window x m in {3,5,8},
  tau via MI first minimum (same as lyapunov_screen).

## Results (median across windows)

| asset | m | lam_obs | aaft_lam | aaft_p95 | aaft_frac_sig | garch_lam | garch_p95 | garch_frac_sig | ewma_lam | ewma_p95 | ewma_frac_sig | signflip_lam | signflip_p95 | signflip_frac_sig | cd_obs | aaft_cd | aaft_frac_sig | garch_cd | garch_frac_sig | ewma_cd | ewma_frac_sig | signflip_cd | signflip_frac_sig |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mai | 3 | 0.0088 | 0.0077 | 0.0100 | 0.17 | 0.0082 | 0.0100 | 0.15 | 0.0077 | 0.0096 | 0.16 | 0.0083 | 0.0098 | 0.12 | 2.56 | 2.58 | 0.21 | 2.55 | 0.00 | 2.53 | 0.00 | 2.58 | 0.22 |
| mai | 5 | 0.0109 | 0.0101 | 0.0120 | 0.38 | 0.0105 | 0.0122 | 0.20 | 0.0097 | 0.0113 | 0.36 | 0.0108 | 0.0122 | 0.14 | 3.60 | 3.68 | 0.34 | 3.59 | 0.05 | 3.51 | 0.02 | 3.66 | 0.34 |
| mai | 8 | 0.0100 | 0.0088 | 0.0106 | 0.37 | 0.0093 | 0.0112 | 0.15 | 0.0088 | 0.0101 | 0.34 | 0.0097 | 0.0112 | 0.07 | 4.64 | 4.85 | 0.49 | 4.66 | 0.10 | 4.46 | 0.06 | 4.70 | 0.34 |
| set | 3 | 0.0085 | 0.0078 | 0.0099 | 0.18 | 0.0077 | 0.0097 | 0.07 | 0.0074 | 0.0097 | 0.14 | 0.0081 | 0.0098 | 0.13 | 2.57 | 2.59 | 0.21 | 2.57 | 0.01 | 2.55 | 0.00 | 2.57 | 0.12 |
| set | 5 | 0.0108 | 0.0099 | 0.0116 | 0.27 | 0.0099 | 0.0117 | 0.25 | 0.0093 | 0.0114 | 0.33 | 0.0102 | 0.0113 | 0.23 | 3.61 | 3.78 | 0.47 | 3.68 | 0.06 | 3.64 | 0.01 | 3.63 | 0.22 |
| set | 8 | 0.0092 | 0.0086 | 0.0101 | 0.34 | 0.0086 | 0.0101 | 0.23 | 0.0084 | 0.0099 | 0.31 | 0.0089 | 0.0100 | 0.22 | 4.70 | 5.09 | 0.55 | 4.87 | 0.08 | 4.73 | 0.02 | 4.72 | 0.21 |
| xau_thb | 3 | 0.0088 | 0.0078 | 0.0100 | 0.30 | 0.0081 | 0.0103 | 0.12 | 0.0080 | 0.0097 | 0.21 | 0.0084 | 0.0097 | 0.14 | 2.57 | 2.58 | 0.05 | 2.56 | 0.00 | 2.55 | 0.00 | 2.57 | 0.02 |
| xau_thb | 5 | 0.0110 | 0.0103 | 0.0121 | 0.19 | 0.0106 | 0.0129 | 0.07 | 0.0105 | 0.0121 | 0.07 | 0.0109 | 0.0124 | 0.07 | 3.68 | 3.73 | 0.09 | 3.70 | 0.02 | 3.64 | 0.00 | 3.69 | 0.07 |
| xau_thb | 8 | 0.0101 | 0.0088 | 0.0106 | 0.16 | 0.0092 | 0.0105 | 0.05 | 0.0092 | 0.0102 | 0.12 | 0.0102 | 0.0112 | 0.07 | 4.87 | 5.03 | 0.26 | 4.95 | 0.02 | 4.76 | 0.00 | 4.87 | 0.19 |

`frac_sig` = fraction of windows where the observed statistic beats
all surrogates (p <= 1/(nsurr+1), the achievable floor).

## Interpretation

Cells where `lam_med` exceeds the surrogate p95 would re-open the
chaos question; cells inside the surrogate band confirm the
stochastic+GARCH reading. See per-window JSON for p-values.

- No asset x m cell shows obs lambda above the surrogate
  p95 — the weak lambda excess seen against
  phase-randomized surrogates sits inside the
  volatility-preserving bands.

- Residual per-window rejections (frac_sig > 0.10, i.e. more than
  ~2x the 0.05 floor expected under a true null) remain in
  9 asset x m cells — concentrated at
  m >= 5 and under the weaker aaft/ewma nulls. Because windows
  overlap (step 63 < 500) these fractions are correlated and
  the effective multiple-testing burden is lower than the cell
  count suggests. Residual rejections persist even under
  signflip — which preserves |r| and hence ALL volatility
  clustering exactly — so they reflect structure beyond an
  iid-sign absolute-return process (odd-order effects such
  as leverage/vol-of-vol, or window-overlap artefacts), not
  deterministic chaos: obs lambda never leaves the surrogate
  band at the median level in any cell.

See `lyapunov-vol-surrogate-2026-12-26.json` (per-window),
`-summary.json` and `-vol.json` (volatility-clustering stats —
note signflip lb_q_med ~= obs while aaft/garch/ewma fall well
below, i.e. only signflip fully preserves real vol clustering).
