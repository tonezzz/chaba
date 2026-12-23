# Signal-processing sweep — 6 aerospace/telemetry methods vs our panels

**Date:** 2026-12-19 · **Card:** `lab-signal-processing-sweep`
**Pre-registration:** `research/signal_sweep.yml` — committed
**before** scoring (commit `02e54fc`); one pre-full-run calibration
amendment (S3 CUSUM constants, commit `0be63d6`, documented in-file),
no post-result spec changes.
**Script:** `experiments/fdi-sector-impact/research/signal_sweep.py`
**Machine output:** `experiments/fdi-sector-impact/data/signal_sweep_summary.json`
+ `signal_sweep_s*_{series}.csv` (gitignored lab data)
**Run:** `<worktree>/.venv/bin/python experiments/fdi-sector-impact/research/signal_sweep.py`
(B=1000 placebo draws, seed=7, full run ~45 s)

Tony's ask (chat 2026-12-19): "what else from NASA science about
signals and error noise can we explore against our database?" —
aerospace telemetry toolkit applied to our price/breadth panels.
Same pre-registration + era-matched placebo + era-split discipline as
`anomaly_sweep.py` / `breadth_sweep.py`; NULLs reported.

## Method notes (approximations documented per card)

- **S1** AR(5) fit by rolling OLS (504d window, ≥252 obs) via
  cumulative-sum normal equations — exact OLS, no approximation.
  Surprise = resid / rolling-60d resid std.
- **S2** REAL BOCPD (Adams & MacKay 2007), Normal-Inverse-Gamma
  predictive, constant hazard 1/250, run-length cap 500 — not binary
  segmentation (offline-only; rejected). First implementation bug
  (cp term used per-run predictives → P(r=0)≡hazard) caught on a
  synthetic step-change test and fixed before the scored run.
- **S3** CUSUM constants calibrated to the prereg's own "~60d median
  spacing" intent: drafted k=0.005/h=0.05 gave ~4d spacing; final
  k=0.02/h=0.50 → 48 alarms, median spacing 64d (h=0.60 sensitivity,
  26 alarms). Breadth = regenerated `set_breadth_daily.csv`
  (291 PIT panels, n_stocks≥100 gate).
- **S4** Permutation entropy m=3, τ=1, 60d rolling — the known
  saturation pitfall confirmed: PE mean ≈ **0.98** on all three
  series (6-pattern ceiling), std ~0.015.
- **S5** PyWavelets `swt` (stationary = maximal overlap), db4,
  levels 1–8 → bands ≈2–4d … 256–512d; input trimmed to a multiple
  of 256 (edge loss ~4% of sample, documented).
- **S6** FFT periodogram on the native rfft grid — regular daily
  sampling makes it equivalent to Lomb-Scargle. Null = **21d-block
  permutation** (B=1000): a plain permutation would destroy all
  autocorrelation and make every peak "significant"; block length
  ≈ longest tested period/6 preserves short-range structure.

## Scorecard

| # | hypothesis | primary stat | n | p_placebo | era-stable? | verdict |
|---|-----------|--------------|---|-----------|-------------|---------|
| S1a | SET50 \|surprise\| Q5−Q1 → \|fwd21\| | +0.48%/21d | 5,511 d | **0.005** | yes (+0.40/+0.44%) | vol-clustering echo (expected); signed fwd NULL |
| S1b | SET50 signed surprise → fwd (reversal dir.) | +0.25%/5d, +0.63%/21d | ~5.5k d | p_greater 0.027/0.011 | yes, **wrong sign** | **NULL** — significant CONTINUATION, opposite of prereg direction |
| S1c | XAUUSD signed surprise → fwd5 (reversal) | **−0.19%/5d** | 5,167 d | p_less **0.017** | yes (−0.15/−0.22%) | **SURVIVES** (weak, single cell) |
| S1d | XAUUSD/USDTHB other cells | — | — | p>0.05 or era-flip | — | **NULL** |
| S2 | BOCPD breaks→post-break drift | see below | 1–3 breaks/series | p>0.14 | n/a | **NULL** (underpowered) + validation finding |
| S3 | CUSUM alarm → index-turn timing-lift | −0.042 (h=0.5) | 48 alarms | 0.63 | flips | **NULL** |
| S4a | SET50 low-PE tercile → \|fwd\| vol | +0.28%/5d, +0.46%/21d | ~5.7k d | **0.001/0.002** | yes | **SURVIVES** (vol-regime feature) |
| S4b | SET50 low-PE → signed fwd | −0.17%/5d, −0.43%/21d | ~5.7k d | p_less 0.039/0.025 | yes (neg/neg) | **SURVIVES** (weak; sign economically odd — likely vol confound) |
| S4c | XAUUSD/USDTHB PE cells | mixed signs | — | era-flip or n.s. | no | **NULL** |
| S5 | wavelet scale atlas | — | — | — | — | **DESCRIPTIVE** (by construction) |
| S6 | spectral peaks 5–120d | XAU ret 7.0d p=0.007 | 6 series-cells | best p=0.007 | **era-inconsistent** | **NULL** (fails era-consistency gate) |

Bonferroni context (~14 scored cells, α≈0.0036): only S4a-SET50-vol
(p=0.001–0.002) clears it; S1c-XAU (p=0.017) and S4b (p=0.025–0.039)
do not.

## S1 — Residual surprise: mostly NULL, one weak survivor

AR(5)-residual surprise is well-behaved (std≈1.0; extremes land on
known event days — 2018-06-15, 2025-12-29, 2020-07-21). The
pre-registered **reversal** direction survives only for **XAUUSD at
F5** (−0.19%/5d top-vs-bottom surprise spread, p=0.017, both era
halves negative). SET50 shows the *opposite* — significant
continuation (top-surprise quintile earns +0.63%/21d more, p=0.011,
era-stable) — i.e. surprise behaves like short-horizon momentum on
equities and reversal on gold. USDTHB NULL both horizons. The
|surprise|→|fwd| cell on SET50 (+0.48%/21d, p=0.005) is plain vol
clustering — real but not novel; noted, not claimed.

## S2 — BOCPD legs: conservative detector, misses the zigzag legs

Real BOCPD (NIG, H=1/250) is *very* conservative on daily returns:
P(r=0)>0.5 yields just **1 break USDTHB (2025-12-29), 3 XAUUSD
(2019-06-20, 2021-06-17, 2022-12-01), 2 SET50 (2006-12-19,
2020-01-27)**; at the descriptive P>0.25 threshold: 1/7/4.

**Validation vs manual legs:** on USDTHB the detector finds **0 of 68**
2%-zigzag pivots within ±10d (recall 0.0 at both thresholds) — and
its single break sits *before* the manual 2026 leg rather than on
it. Interpretation: zigzag legs are price-reversal points; BOCPD on
returns detects sustained mean/variance regime shifts — different
objects. The breaks it does find coincide with genuine vol-regime
breaks (XAU 2019-06, 2021-06, 2022-12 ≈ gold bull turns; SET50
2020-01-27 ≈ pre-COVID vol shift). **Missed-leg list for the manual
method:** BOCPD flags 2025-12-29 on USDTHB — ~8 months before the
2026-08→12 +4.65% leg the deep-legs report documents; an early-warning
candidate worth a footnote, not a signal (n=1).

**Post-break drift:** n=1–3 breaks/series → underpowered, all
p>0.14 → **NULL**. SET50 F5 mean |fwd_exc| +6.3% p=0.023 is two
observations (2006, 2020) — reported, not believed.

## S3 — CUSUM on breadth: NULL

48 alarms (h=0.50) / 26 (h=0.60). Timing-lift stat (turn-within-+5d
minus turn-within-−5d) = **−0.042, p=0.63** — alarms do NOT precede
index turns; if anything the pre-window is slightly richer (post
0.60 vs pre 0.65). The B2a reference episodes show the same sign
(−0.105) — divergence-top entries also don't time turns better than
chance under this definition. Era halves flip. **CUSUM on
pct_adv−50 adds nothing over the raw breadth state.**

## S4 — Permutation entropy: SET50 vol-regime cell survives

PE saturates at ~0.98 (m=3 ceiling — the known pitfall; the
low-tercile tail is where all information lives). On **SET50**,
low-PE (structured) terciles precede higher forward |returns|:
+0.28%/5d (p=0.001), +0.46%/21d (p=0.002), era-stable — survives even
Bonferroni. Signed direction also "survives" (−0.43%/21d, p=0.025)
but with an economically odd sign and likely vol-confounded →
reported as weak. XAUUSD and USDTHB cells are era-inconsistent →
NULL. vs the FLAT-regime ledger: PE is a usable *vol* regime
feature on SET only — candidate input to the regime overlay, not a
standalone signal.

## S5 — Wavelet scale atlas (DESCRIPTIVE)

Energy is dominated by the finest scales (j=1: 50%, j=2: 23% of
return variance — normal for daily returns). Feature→detail
correlations (|corr|, where each anomaly "lives"):

| feature | j1 (2-4d) | j2 (4-8d) | j3 (8-16d) | j4 (16-32d) | j5 (32-64d) | j6-8 (64-512d) |
|---|---|---|---|---|---|---|
| −ret5 (5d reversal) | −0.07 | −0.12 | +0.05 | +0.19 | **+0.25** | +0.22/+0.15/+0.15 |
| ret21 (21d momentum) | +0.03 | +0.05 | +0.05 | +0.01 | −0.18 | **−0.29/−0.25/−0.30** |
| fwd5 | −0.07 | +0.07 | **−0.40** | **−0.41** | −0.36 | −0.27/−0.17/−0.15 |
| fwd21 | −0.03 | −0.05 | −0.01 | +0.04 | −0.06 | **−0.41/−0.33/−0.30** |
| TOM (first-3d × ret) | +0.10 | −0.01 | −0.08 | −0.06 | −0.06 | ~0 |

Reading: the **5d reversal anomaly projects onto the 16–64d wavelet
bands** (j4–j5), NOT the 2–8d band its name suggests — the reversal
is a slow-scale phenomenon sampled at 5d. **21d momentum lives at
64–512d** (trend scales). **TOM lives at 2–4d** as expected. Forward
returns anti-correlate with mid scales (j3–j4 ≈ −0.4) — the
reversal footprint again. Useful as a scale-atlas reference for
future multiscale designs; not a signal.

## S6 — Spectral/cyclic: NULL

Best cell: XAUUSD returns peak at **7.0d, p=0.007** — but era-split
peaks 9.7d vs 7.0d (>20% tolerance) → fails the pre-registered
era-consistency gate → NULL. XAU |returns| shows a consistent ~7d
vol cycle (era peaks 6.99/7.00) but p=0.19 vs the block-permutation
null → NULL. SET50 ret peak 11.8d p=0.24; USDTHB nothing. **No
non-calendar cycle survives.**

## Which method earned its keep

1. **S4 permutation entropy** — the only method with a Bonferroni-
   clean survivor (SET50 low-PE → higher forward vol). Cheap to
   compute, honest regime feature; worth folding into the FLAT/
   regime-overlay ledger as a candidate covariate.
2. **S5 wavelet atlas** — earned its keep as *infrastructure*: it
   tells us the 5d-reversal "anomaly" is really a 16–64d-scale
   phenomenon, which should reshape how we test it (longer-horizon
   features, not 5d bars).
3. **S2 BOCPD** — earned partial keep: too conservative for legs
   (0/68 zigzag recall) but produced an unexplained early-warning
   break (USDTHB 2025-12-29) and clean vol-regime timestamps;
   keep as a *descriptive* regime tool, not a signal.
4. **S1/S3/S6** — NULL. The AR-surprise toolkit mostly re-derives
   vol clustering + short-horizon momentum/reversal already in the
   ledger; CUSUM adds nothing over raw breadth state; no hidden
   cycles.

## Files

- `research/signal_sweep.yml` — prereg (2 commits, pre-scoring)
- `experiments/fdi-sector-impact/research/signal_sweep.py` — scorer
- `experiments/fdi-sector-impact/data/signal_sweep_summary.json` +
  `signal_sweep_s1_surprise_*.csv`, `signal_sweep_s2_breaks_*.csv`,
  `signal_sweep_s3_alarms_*.csv`, `signal_sweep_s4_pe_*.csv`
  (gitignored)
- Trail: `docs/ssot/jobs/lab/2026-12-19-signal-processing-sweep.yml`
