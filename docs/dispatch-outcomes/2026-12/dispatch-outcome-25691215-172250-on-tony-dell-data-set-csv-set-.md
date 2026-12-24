# Dispatch outcome — signal-geom-spectral-screen (MED-2574)

## What was done

Built `experiments/trading-strategy-eval/spectral_screen.py` and ran the
spectral band screen specified by the card: SET index, MAI, XAUUSD,
USDTHB, XAUTHB (xau×thb), DXY, plus a SET-EW equal-weight PIT bench
built from `set_pit_stocks` gated by `set_constituents_pit.csv`
membership intervals (delisted names included). Bands {2-4d, 4-8d,
8-16d, 16-32d, 32-64d, 64d+} × flavors {mom, rev} × horizons
{1,5,20,63}d through `clustered_edge.py` inference (Newey-West t,
IS/OOS split-half, BH-FDR q=0.05, 30bp RT cost).

Key design addition beyond spec: **two decompositions** — the spec'd
zero-phase PyWavelets DWT (db4 level-5, upper bound only) AND a causal
scipy Butterworth band-pass matched to the same bands. Verdicts are
driven by the causal pass because the DWT is non-causal.

## Result

- **No band is predictive.** 0/672 causal event-study cells survive
  FDR+cost+IS/OOS. The zp pass shows 123 "survivors" — proven
  lookahead artifacts cell-by-cell (e.g. SET 2-4d rev h1: zp +44.7bp
  t=21.5 → causal −5.1bp t=−2.4).
- **Bands 2-4d…32-64d = regime-feature**: band energy forecasts
  next-day/5d |returns| (31/168 causal vol cells survive, concentrated
  on SET/MAI/SET-EW/XAUTHB/DXY at h1–h5, t up to +9.8).
- **64d+ = dead** on both legs.
- **SOPWAV**: causal band-sum forecast loses to historical mean on all
  7 series (zp version's 72–75% hit rate is lookahead).
- **mom6 reference**: ~dead too — 1/56 cells (MAI evt-up h5).
- Closest directional call: SET-EW 8-16d rev-dn h5 (p=0.0013,
  IS/OOS +61.4/+61.7bp) — fails BH-FDR; flagged in report as a
  possible pre-registered retest candidate.

## Deliverables (commit 02e9804a192 on dispatch branch)

- `docs/reports/edge-exhaust/spectral-screen-2026-12-15.md` — report
- `docs/reports/edge-exhaust/spectral-screen-2026-12-15.json` — full
  cell-level artifact (1.4MB)
- `experiments/trading-strategy-eval/spectral_screen.py` — screen code
- `experiments/trading-strategy-eval/multiple_testing_census.py` —
  added `spectral-band-screen` family (1,680 variants); regenerated
  `multiple-testing-2026-12-15.json` (totals 2,763/4,686)

## How to verify

```bash
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/spectral_screen.py \
  --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out-json /tmp/spectral-check.json
# expect: [causal] evt=672 surv=0 vol=168 vol_surv=31
```

Note: PyWavelets 1.10.0 was pip-installed into the lab venv
(`experiments/gold-thb-usd-causality/.venv`) per the card spec;
EMD was not needed.

## lessons:

- `clustered_edge.day_baselines` is cross-sectional only — on a
  single series it returns the signal's own observation as baseline
  and zeroes every event-study diff; single-series screens need a
  scalar unconditional-mean baseline (see `cell_stats_excess`).
- Zero-phase wavelet reconstruction is non-causal: DWT band signals
  contain future data within ±(2^j·7) bars. Any spectral screen must
  pair the DWT pass with a causal band-pass check — the zp pass
  manufactured t≈20 out of nothing here.
- `pd.concat(frames, axis=1)` over per-symbol return panels yields an
  unsorted union DatetimeIndex — `sort_index()` before cumulating or
  the bench is a shuffled time series.
