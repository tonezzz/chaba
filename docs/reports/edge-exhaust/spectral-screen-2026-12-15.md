# Spectral screen — wavelet/band-pass frequency bands — edge-exhaust (2026-12-15)

Card: `signal-geom-spectral-screen` (MED-2574) · Machine-readable
artifact: `spectral-screen-2026-12-15.json` (same dir) · Code:
`experiments/trading-strategy-eval/spectral_screen.py` (screen) over
`clustered_edge.py` (inference).

**Verdict: no band is predictive — five of six are regime-features,
one is dead.** Across 7 series × 6 frequency bands × 2 signal flavors
× 4 horizons, **zero** causal event-study cells survive BH-FDR +
30bp cost + IS/OOS consistency (0/672). The bands do carry real
*volatility-regime* information (31/168 causal vol cells survive,
concentrated at h=1–5d), but nothing that predicts return *direction*
beyond what mom6 already fails to deliver. The zero-phase wavelet
pass produces 123 apparent survivors — all lookahead artifacts, as
the causal pass demonstrates cell-by-cell.

| band | period | verdict | why |
|---|---|---|---|
| 2-4d | ~3d | regime-feature | vol leg survives (8 cells); direction dead |
| 4-8d | ~6d | regime-feature | vol leg survives (6 cells); direction dead |
| 8-16d | ~12d | regime-feature | vol leg survives (8 cells); closest directional near-miss lives here |
| 16-32d | ~24d | regime-feature | vol leg survives (5 cells); direction dead |
| 32-64d | ~48d | regime-feature | vol leg survives (4 cells); direction dead |
| 64d+ | trend | **dead** | nothing survives on either leg |

## 1. Question & data

Card question: *does any frequency band of SET / MAI / gold / FX /
DXY carry predictive power that mom6 (126d lookback) misses?* Plus a
SOPWAV-style check: does a sum-of-band-components forecast beat the
historical mean?

Series screened (all local lab data, `--data-dir`):

| series | source | span | bars |
|---|---|---|---|
| SET | `set.csv` close | 2000-01 → 2026-12-14 | 6,573 |
| MAI | `mai.csv` close | 2002-09 → 2026-12-14 | 5,910 |
| DXY | `dxy.csv` close | 2010-12 → 2026-12-14 | 4,026 |
| XAUUSD | `xau_usd.csv` close | 2014-11 → 2026-12-14 | 3,155 |
| USDTHB | `usd_thb.csv` close | 2014-11 → 2026-12-14 | 3,155 |
| XAUTHB | xau_usd × usd_thb | 2014-11 → 2026-12-14 | 3,155 |
| SET-EW | equal-weight PIT bench | 2005-01 → 2026-12-14 | 5,345 |

SET-EW bench: daily equal-weight mean return across `set_pit_stocks`
names gated to SET50∪SET100 PIT membership intervals
(`set_constituents_pit.csv`; delisted names included) — the same
universe convention as the candlestick screen.

## 2. Method

**Two decompositions, same inference.** This is the load-bearing
design choice of the screen:

- `zp` — level-5 DWT (PyWavelets `db4`, symmetric padding) of
  log-price. Detail level *j* covers periods [2^j, 2^(j+1)] days at
  daily sampling, so d1…d5 + approx map exactly onto the spec grid
  {2-4d, 4-8d, 8-16d, 16-32d, 32-64d, 64d+}. **Non-causal**: each
  reconstructed value at *t* mixes data within roughly
  ±(2^j·7) bars — d5 reaches ±224d. Treated strictly as an in-sample
  upper bound.
- `causal` — scipy Butterworth band-pass (order 3, `sosfilt`,
  forward-only) on log-price with edges matched to the same bands
  (2-4d: [0.25,0.499] cyc/d … 64d+: lowpass 1/64 cyc/d). Uses only
  past data; filter group delay is part of the signal. **This is the
  honest, tradeable check** and drives every verdict.

**Features** per band (standardized by trailing-252d std, causal):

- `mom` — band momentum: b_j(t) − b_j(t−L_j), L_j = band centre
  {3,6,12,24,48,96}d.
- `rev` — band reversion: −(b_j(t) − mean(b_j, 2·L_j)).

**Inference** per (series, band, flavor, horizon h ∈ {1,5,20,63}d),
entry at signal-close → exit close+h (registry convention):

- `evt-up`/`evt-dn` — event study: z > +1 fires long, z < −1 fires
  short. Edge vs the **scalar unconditional mean** forward return
  (single-series screens can't use `day_baselines` — it collapses to
  the same observation per day; see §5 pitfall), Newey-West t with
  lag h−1, IS/OOS split-half on daily diffs, BH-FDR q=0.05 across the
  672-cell event grid, cost = 30bp round trip.
- `allday` — every-day direction timing (signed fwd ret vs
  unconditional mean; descriptive, no cost gate).
- `vol` — band energy e_j = rolling-mean(b_j², L_j), high vs low
  median split → edge in mean |fwd ret| (volatility forecasting, not
  direction). Separate 168-cell BH grid.
- `mom6` reference — same evt + allday machinery on 126d momentum.

**SOPWAV-style leg** — per series, one-step-ahead log-return forecast
= Σ_j AR(1) forecasts of the six band components (φ and component
means on the IS 60%, OOS 40%) vs historical-mean and random-walk
benchmarks; OOS MSE + directional hit rate, run on both
decompositions.

## 3. Results

### 3.1 Direction: nothing survives causally

| pass | evt cells | BH+cost+IS/OOS survivors |
|---|---|---|
| zp (non-causal) | 672 | **123** |
| causal | 672 | **0** |

The zp survivors are concentrated exactly where lookahead is worst —
2-4d through 32-64d, both flavors, all series — and the causal pass
kills every one of them. Headline cell, SET index:

| cell | zp edge | zp t | causal edge | causal t |
|---|---|---|---|---|
| 2-4d rev, h1 | +44.7bp | +21.5 | **−5.1bp** | −2.4 |
| 8-16d rev, h5 | +78.1bp | +9.7 | **−1.5bp** | −0.2 |
| 8-16d mom, h5 | −84.6bp | −10.7 | −26.2bp | −3.0 |

SOPWAV tells the same story: the zp band-sum "forecast" hits the sign
of next-day returns 71–75% of the time (vs ~51% for the mean
benchmark) — impossible for a real daily signal — while the causal
version hits 45–50% (≈chance) and its MSE is **worse than the
historical mean on all 7 series**. Sum-of-selected-bands adds
nothing.

### 3.2 Closest directional calls (all fail the bar)

| cell | edge | t | p | mean_net | IS / OOS edge | note |
|---|---|---|---|---|---|---|
| SET-EW 8-16d rev-dn h5 | +61.5bp | +3.22 | 0.0013 | +22.5bp | +61.4 / +61.7 | fails BH-FDR (672 cells); eerily symmetric IS/OOS — worth a pre-registered single-hypothesis retest |
| SET 8-16d rev-dn h5 | +44.9bp | +3.06 | 0.0023 | **−2.2bp** | +44.8 / +45.1 | gross < 30bp cost |
| MAI 8-16d rev-dn h5 | +39.9bp | +2.26 | 0.024 | +7.2bp | +12.1 / +67.6 | OOS-driven, weak IS |
| USDTHB 32-64d rev-dn h63 | +103.3bp | +2.12 | 0.034 | +81.5bp | +114.1 / +92.6 | long-horizon, t too small |

The recurring shape — `rev` flavor, `dn` side (short when the band is
stretched up), h=5 — is the same mid-horizon reversion the dead
momentum variants already probed; nothing here is incrementally new.

### 3.3 mom6 reference

mom6 is itself ~dead on this machinery: **1 survivor of 56 cells** —
`MAI mom6 evt-up h5` (edge +50bp, net +22bp, t=3.17, p surviving its
own 56-cell FDR). On SET/SET-EW/XAUUSD/XAUTHB/DXY/USDTHB mom6 shows
no directional edge at any horizon — consistent with the wave-1
scorecard findings that killed the momentum variants.

### 3.4 Volatility regime: the bands earn their keep here

31/168 causal vol cells survive (vs 55 zp — the gap is smaller here
because vol clustering is real and persistent, not lookahead).
Survivors concentrate at **h=1 (20 cells) and h=5 (10 cells)**, led by
the equity complex:

| series | surviving band×horizon cells (count) |
|---|---|
| MAI | 8-16d h1/h5, 4-8d h1/h5, 2-4d h1/h5, 16-32d h1 (7) |
| SET | 2-4d h1, 4-8d h1, 8-16d h1, 32-64d h1/h5 (5) |
| SET-EW | 2-4d h1, 4-8d h1, 8-16d h1 (3) |
| XAUTHB | 2-4d..16-32d h1 + several h5 (7) |
| DXY | all five detail bands h1 + 16-32d h5 (7) |
| USDTHB | 8-16d h5, 32-64d h5 (2) |

Typical magnitudes: high band-energy days carry **+10–18bp excess
|1d return|** on SET/SET-EW/MAI (t up to +9.8), **+17–33bp at h5** —
i.e., band energy is a usable short-horizon vol-state variable. This
is regime information (position sizing / vol targeting), not alpha.

## 4. Interpretation

- **The card's headline question is answered: no.** No frequency band
  predicts SET/gold/FX returns direction beyond mom6 — and mom6
  itself is effectively dead. The 64d+ trend band is dead outright.
- **The wavelet-lookahead trap is the real finding of this screen.**
  Any future spectral work in this repo must use the causal
  decomposition (or equivalent) — a zero-phase DWT screen will
  manufacture t-stats of 10–20 out of nothing. The zp pass is kept in
  the JSON precisely as the cautionary artifact.
- **Regime-feature verdicts are actionable but narrow:** band energy
  → |ret| at h≤5d is genuine (IS/OOS-consistent on the equity
  complex). If a vol-targeting overlay is ever carded, these bands
  are candidate inputs — but that is a different strategy class than
  the directional screens this program runs.
- Registry: **no new entries.** Recommend recording
  `spectral-band-direction` as `reject` alongside the other dead
  signal-geometry variants; the vol leg does not meet the registry's
  return-based bar.

## 5. Reproduce & pitfalls

```bash
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/pip install PyWavelets
# (PyWavelets 1.10.0 installed into the lab venv for this card)
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    experiments/trading-strategy-eval/spectral_screen.py \
    --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
    --out-json docs/reports/edge-exhaust/spectral-screen-2026-12-15.json
```

Runtime ~2 min on tony-dell. Census updated: `spectral-band-screen`
family = 1,680 variants / ~2,400 runs added to
`multiple_testing_census.py` (regenerated
`multiple-testing-2026-12-15.json`, totals now 2,763 / 4,686).

**Pitfalls hit (for KNOWN_PITFALLS):**

1. `clustered_edge.day_baselines` is built for cross-sectional
   panels — on a single series it returns the signal's own
   observation as baseline and zeroes every event-study diff. Single-
   series screens need a scalar unconditional-mean baseline
   (`cell_stats_excess` here).
2. Zero-phase wavelet reconstruction is non-causal — DWT band
   "signals" contain future data within ±(2^j·filter_len/2) bars.
   Always pair a zp spectral screen with a causal band-pass check
   before believing any t-stat.
3. `pd.concat(frames, axis=1)` on per-symbol return panels produces
   an **unsorted union DatetimeIndex** — `sort_index()` before
   cumulating, or the "index" is a shuffled time series.
