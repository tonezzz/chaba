# Spectral stability probe — SET50 + gold-THB periodograms — 2026-12-19

Card: `lab-spectral-stability-probe-set50-gold` · Code:
`experiments/trading-strategy-eval/spectral_periodogram.py` ·
Machine-readable artifact: `spectral-stability-2026-12-19.json`
(same dir).

**Verdict: UNSTABLE — no stable cycles; recommend KILL.** No spectral
peak on any series clears the white-noise floor (every top peak has
`wn_exceed_prob ≥ 0.37`; the single largest, SET50 @ 11.8td, would be
exceeded by chance in ~37% of pure-noise realizations). Band-integrated
power is flat-spectrum within ~1pp everywhere. The one marginal
feature — a broad ~2–3-week hump — reappears across windows but sits
at noise level and is decaying in the most recent window. The
optional stage-2 (spectral-band power as regime feature) is gated on
stability and is **not pursued**; the prior wavelet screen
(`edge-exhaust/spectral-screen-2026-12-15.md`) already showed bands
carry volatility-regime information only, never direction.

## 1. Data

| series | source files (lab `data/`, tony-dell exec checkout) | span | returns n | ret σ |
|---|---|---|---|---|
| SET50 | `set50.csv` close | 2001-09-14 → 2026-12-18 | 5,817 | 1.34%/d |
| GOLDTHB-LONG | `xau_usd_spliced.csv` × `usd_thb_extended.csv` (inner join) | 1991-06-21 → 2026-12-11 | 8,117 | 1.22%/d |
| GOLDTHB-CLEAN | `xau_usd.csv` × `usd_thb.csv` (GC=F-revised gold, repaired FX) | 2014-11-07 → 2026-12-11 | 3,152 | 0.97%/d |

GOLDTHB = XAUUSD close × USDTHB close (same convention as
`set_flat_regime_defensive` / causality screen). LONG uses the
Perth+GC=F splice with documented pre-2003 THB bad ticks
(`data/SEAM.md`); CLEAN is the robustness leg on the repaired
2014+ series. Data-quality flags: SET50 has 15 calendar-gap returns
(>5d between bars — incl. the 2005-10-05→12 hole that prints as a
17.7% "return") and 2 days |r|>15% (both real crash days,
2006-12-19/20); GOLDTHB-LONG has 6 gap returns, 1 |r|>15%
(1997-07-02 Asian-crisis THB devaluation — real). Clipping SET50
returns at ±8%/±12% moves no peak by >0.02pp — results are not
drug by outliers.

## 2. Method

Daily simple returns → demean → Hann taper → one-sided FFT
periodogram, power normalized so bin shares sum to 1 (fraction of
return variance per bin). Bin *k* ↔ period *N/k* trading days
(~5td ≈ 1 week, ~21td ≈ 1 month). Rayleigh resolution Δf = 1/N;
in period terms ΔP ≈ P²/N trading days — all reported peaks have
rel. resolution ≤1.1% (rayl_rel column in JSON), i.e. well resolved
*as bins*, though see §4 for the cluster caveat.

White-noise null: under iid returns each bin share ~ Exp(mean 1/M),
M ≈ N/2 bins; `wn_expected_max_share` = ln(M)/M and per-peak
`wn_exceed_prob` = P(any of M bins ≥ that share) ≈
1−exp(−M·e^(−M·s)). Peaks with wn_p < 0.10 count as "significant".

Stability: consecutive non-overlapping windows (~5y = 1,250 bars for
the long series; ~3y = 750 bars for the 12y CLEAN leg → 4 windows +
a dropped 158-bar tail). A full-sample top-5 period "reappears" in a
window if the window's own top-5 (same ≥10td cycle filter) contains
a peak within max(8%, 1.5·P/N_win) relative distance, provided ≥4
cycles fit (P ≤ N_win/4).

No denoising/filtering was applied — returns need no causal filter
at this stage. If a future card ever wants band-power features, the
look-ahead-safe path already exists: forward-only Butterworth
`sosfilt` as in `spectral_screen.py` (the zero-phase DWT variant in
that screen is an in-sample upper bound only).

## 3. Top-5 dominant periods (full sample)

Raw top-5 is dominated by 2–5-trading-day noise (microstructure);
the economically meaningful table restricts to period ≥ 10td
(~2 weeks). "share" = % of total return variance in the peak bin;
wn_p = white-noise exceedance prob.

### SET50 (n=5,817; WN expected max share 0.274%)

| period | ~weeks | ~months | share | wn_p |
|---|---|---|---|---|
| 11.8 td | 2.4 | 0.6 | 0.301% | 0.37 |
| 13.2 td | 2.6 | 0.6 | 0.221% | 0.99 |
| 12.6 td | 2.5 | 0.6 | 0.216% | 1.00 |
| 11.1 td | 2.2 | 0.5 | 0.201% | 1.00 |
| 47.3 td | 9.5 | 2.3 | 0.159% | 1.00 |

### GOLDTHB-LONG (n=8,117; WN max 0.205%)

| period | ~weeks | ~months | share | wn_p |
|---|---|---|---|---|
| 26.1 td | 5.2 | 1.2 | 0.112% | 1.00 |
| 19.4 td | 3.9 | 0.9 | 0.112% | 1.00 |
| 55.2 td | 11.0 | 2.6 | 0.098% | 1.00 |
| 28.4 td | 5.7 | 1.4 | 0.093% | 1.00 |
| 12.5 td | 2.5 | 0.6 | 0.090% | 1.00 |

### GOLDTHB-CLEAN (n=3,152; WN max 0.467%)

| period | ~weeks | ~months | share | wn_p |
|---|---|---|---|---|
| 10.9 td | 2.2 | 0.5 | 0.471% | 0.61 |
| 11.4 td | 2.3 | 0.5 | 0.446% | 0.75 |
| 12.1 td | 2.4 | 0.6 | 0.351% | 1.00 |
| 13.4 td | 2.7 | 0.6 | 0.229% | 1.00 |
| 35.4 td | 7.1 | 1.7 | 0.220% | 1.00 |

## 4. Power concentration — spectrum is essentially flat

Band shares vs the flat-spectrum expectation for the same bandwidth
(share% / expected%):

| band (period, td) | SET50 | GOLDTHB-LONG | GOLDTHB-CLEAN |
|---|---|---|---|
| 2–5 | 60.4 / 60.0 | 65.1 / 60.0 | 63.1 / 60.0 |
| 5–10 | 19.0 / 20.1 | 18.6 / 20.0 | 18.8 / 20.1 |
| 10–21 | 11.6 / 10.5 | 9.4 / 10.5 | 11.9 / 10.5 |
| 21–63 | 5.8 / 6.4 | 5.2 / 6.4 | 4.0 / 6.4 |
| 63–126 | 1.9 / 1.6 | 1.1 / 1.6 | 1.2 / 1.7 |
| 126–252 | 0.6 / 0.8 | 0.4 / 0.8 | 0.7 / 0.9 |
| >252 | 0.9 / 0.8 | 0.4 / 0.8 | 0.6 / 0.8 |

No band deviates from flat by more than ~1.4pp (SET50 10–21td) or
~2.4pp (GOLDTHB-LONG 2–5td, explained by the product-series
microstructure). ~60% of variance sits in the 2–5td band simply
because that band holds ~60% of the bins — i.e. the spectrum is
white. This is the return-periodogram signature of weak-form
efficiency; volatility clustering (which is real — see prior
screens) lives in the spectrum of |r|/r², not of r.

## 5. Stability check

Reappearance = fraction of assessable windows whose own top-5
(≥10td) contains a matching peak. med_powratio = median over windows
of (window share at matched peak)/(full-sample share).

| series | period | reappear | med powratio |
|---|---|---|---|
| SET50 | 11.8 td | 5/5 = 1.00 | 1.06 |
| SET50 | 13.2 td | 4/5 = 0.80 | 0.43 |
| SET50 | 12.6 td | 5/5 = 1.00 | 0.68 |
| SET50 | 11.1 td | 3/5 = 0.60 | 0.88 |
| SET50 | 47.3 td | 0/5 = 0.00 | 1.54 |
| GOLDTHB-LONG | 26.1 td | 2/7 = 0.29 | 0.69 |
| GOLDTHB-LONG | 19.4 td | 2/7 = 0.29 | 0.52 |
| GOLDTHB-LONG | 55.2 td | 1/7 = 0.14 | 2.22 |
| GOLDTHB-LONG | 28.4 td | 3/7 = 0.43 | 1.95 |
| GOLDTHB-LONG | 12.5 td | 4/7 = 0.57 | 1.47 |
| GOLDTHB-CLEAN | 10.9 td | 3/4 = 0.75 | 1.05 |
| GOLDTHB-CLEAN | 11.4 td | 2/4 = 0.50 | 0.84 |
| GOLDTHB-CLEAN | 12.1 td | 3/4 = 0.75 | 0.20 |
| GOLDTHB-CLEAN | 13.4 td | 4/4 = 1.00 | 1.72 |
| GOLDTHB-CLEAN | 35.4 td | 0/4 = 0.00 | 1.12 |

**Reading it honestly:**

- The SET50 11.1–13.2td "reappearances" are **one feature, not
  four**: all four periods sit inside the same ~2–2.6-week hump and
  are mutually within the 8% match tolerance, so each window's
  match may be the same bump counted four times. Treat as a single
  ~12td candidate.
- That candidate is (a) at/below the white-noise floor
  (wn_p 0.37–1.00), and (b) **decaying**: the 10–21td band share is
  11.0/12.5/10.8/10.3/8.4% across the five SET50 windows and
  9.2/12.5/9.0/7.3% across the four GOLDTHB-CLEAN windows — the
  recent window is the weakest on both series.
- GOLDTHB-LONG shows *no* persistence at all (best 4/7 on a
  noise-floor 12.5td blip); its 10–21td band is actually *below*
  flat expectation (9.4% vs 10.5%).
- Nothing at monthly+ horizons (35–55td) survives anywhere.

## 6. Verdict & recommendation

**UNSTABLE → KILL the FFT-for-trading direction on these series at
daily frequency.** There is no periodicity to harvest: the return
spectra are flat within noise, the only recurring hump is at the
noise floor and fading, and sub-period stability fails exactly where
it matters (monthly+ cycles: 0 reappearances everywhere). This is
cheap confirmation of what the wavelet screen found from the
predictive side (0/672 directional cells) — the two probes agree:
no exploitable frequency structure in SET50 / gold-THB daily
returns.

Stage 2 (spectral-band power as a sector-mom12 regime *feature*)
does not trigger — its precondition (stable bands) failed. If band
energy is ever wanted as a regime feature, the honest object is the
**volatility spectrum** (periodogram of r² or |r|), where
clustering actually lives — and `regime_overlay_features.py` /
the wavelet screen's vol leg already covers that ground. No new
card recommended; revisit only if a specific mechanism (e.g. SET
weekly-options expiry calendar) is proposed, in which case test the
*named* calendar directly rather than re-running the periodogram.

## Caveats

- Periods are in trading days; ~21td ≈ 1 month, ~63td ≈ 1 quarter.
- Rayleigh: at N≈3–8k the resolution is fine for the reported
  periods, but windows of 750–1,250 bars cannot assess periods
  >~190–310td — long-horizon stability is untested by construction
  (25y+ series would be needed).
- GOLDTHB-LONG inherits the documented pre-2003 `usd_thb_extended`
  bad ticks and the xau splice (splice-day return −0.24%, small);
  CLEAN leg agrees qualitatively, so the verdict is not splice-
  driven.
- The white-noise null ignores GARCH-type dependence; for *returns*
  that dependence is weak (returns ≈ uncorrelated) so the flat-
  spectrum reading stands, but wn_p values are approximate
  (Hann taper correlates neighbouring bins → effective M is
  smaller → true p-values are, if anything, slightly *larger*).
- CLEAN leg's last ~7 months fall outside all windows (tail <
  min window); full-sample peaks include them.
