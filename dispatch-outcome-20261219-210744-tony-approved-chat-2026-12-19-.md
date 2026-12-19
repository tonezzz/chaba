# Dispatch outcome — lab-signal-processing-sweep (attempt 2)

## What was done

Full pre-registered signal-processing sweep per card spec, on dispatch
branch `dispatch/20261219-210744-tony-approved-chat-2026-12-19-`
(commits `02e54fc`, `0be63d6`, `ac225a2`; not pushed).

**Deliverables**
- `research/signal_sweep.yml` — pre-registration of all 6 hypotheses,
  committed BEFORE any scoring (attempt-1 failure was zero commits;
  this run lands prereg + scorer + results).
- `experiments/fdi-sector-impact/research/signal_sweep.py` — scorer,
  numpy/scipy/pandas + pywt/statsmodels in worktree `.venv` (built this
  session; system python3 has no numpy on con01).
- `docs/reports/signal-sweep-2026-12-19.md` — full report + scorecard.
- `docs/ssot/jobs/lab/2026-12-19-signal-processing-sweep.yml` — trail.
- `docs/ssot/idea-register.yml` — 2 new entries + experiment_counts.
- Machine outputs (gitignored): `experiments/fdi-sector-impact/data/
  signal_sweep_summary.json` + per-series CSVs; breadth regenerated
  via `live/derive_set_breadth.py` (stdlib) into gitignored data/.

## Results (verdicts per method)

| method | verdict |
|---|---|
| S1 AR-surprise | XAUUSD F5 reversal SURVIVES weak (p=0.017, fails Bonferroni); SET50 shows opposite-sign continuation (NULL per prereg direction); USDTHB NULL |
| S2 BOCPD legs | NULL drift (n=1–3 breaks, underpowered); validation: real Adams-MacKay BOCPD finds 0/68 manual zigzag legs ±10d — different object; flagged USDTHB 2025-12-29 ~8mo before documented 2026 leg |
| S3 CUSUM breadth | NULL — timing-lift −0.042, p=0.63; constants calibrated to prereg's ~60d-spacing intent (k=0.02/h=0.50, documented deviation) |
| S4 permutation entropy | SET50 low-PE→fwd-vol SURVIVES (p=0.001/0.002, era-stable, Bonferroni-clean); signed cell weak; XAU/USDTHB era-flip NULL |
| S5 wavelet atlas | DESCRIPTIVE — 5d reversal lives at 16–64d scales, 21d momentum 64–512d, TOM 2–4d |
| S6 spectral | NULL — best p=0.007 (XAU 7d) fails era-consistency gate |

**Which earned its keep:** S4 (usable regime covariate candidate),
S5 (scale-atlas reference), S2 partial (descriptive regime tool).
S1/S3/S6 NULL.

## How to verify

- `cd <worktree> && .venv/bin/python experiments/fdi-sector-impact/
  research/signal_sweep.py` (~45s, B=1000 seed=7) reproduces
  `data/signal_sweep_summary.json`.
- Prereg-before-scoring: `git log --follow research/signal_sweep.yml`
  (02e54fc precedes scorer commit 0be63d6 and results ac225a2).
- Report tables match summary JSON; zigzag recall computed vs
  `usdthb_sentiment_legs.py` 2% convention.

## Notes / deviations (documented, not silent)

- BOCPD first implementation had cp-term bug (P(r=0)≡hazard);
  caught on synthetic step-change, fixed pre-scored-run.
- S3 CUSUM constants recalibrated after --quick spacing check showed
  ~4d vs prereg's stated ~60d intent; amendment committed before the
  full run and recorded in the prereg file.
- S6 null = 21d-block permutation (plain permutation would trivialize
  every peak); FFT periodogram used — equivalent to Lomb-Scargle on
  regular sampling.
- Data: reused tier CSVs via symlinks; `set_breadth_daily.csv`
  regenerated from `set_pit_stocks` panels (same derivation as
  breadth-sweep run).

spec_coverage:
  - item: "Pre-register ALL in research/signal_sweep.yml BEFORE scoring"
    status: done
    note: "committed 02e54fc (+calibration 0be63d6) before scorer/results commits"
  - item: "S1 residual-surprise -> forward returns"
    status: done
    note: "AR(5) rolling-OLS surprise, 3 series x 2 horizons, quintile spreads + label-permutation placebo"
  - item: "S2 BOCPD legs + validation vs usd-thb-deep-legs + breaks->fwd table"
    status: done
    note: "real Adams-MacKay BOCPD; timestamped break lists in data/ + report; zigzag recall 0/68 documented; drift table NULL"
  - item: "S3 CUSUM on breadth timing-lift vs B2a/turns"
    status: done
    note: "h=0.50/0.60, block-permutation placebo, B2a reference stat included"
  - item: "S4 permutation entropy regime"
    status: done
    note: "m=3 tau=1 60d rolling, tercile->fwd vol/returns, FLAT-regime comparison in report"
  - item: "S5 wavelet timescale map / scale atlas"
    status: done
    note: "pywt.swt db4 L1-8, feature-detail corr atlas in report (DESCRIPTIVE)"
  - item: "S6 spectral/cyclic Lomb-Scargle or FFT + permutation null"
    status: done
    note: "FFT periodogram (equivalent), 21d-block permutation null B=1000, era-consistency gate"
  - item: "METHOD numpy/scipy/pandas, check .venv, document approximations"
    status: done
    note: "worktree .venv built; approximations documented in report + prereg"
  - item: "All results to docs/reports/signal-sweep-<date>.md + scorecard"
    status: done
    note: "docs/reports/signal-sweep-2026-12-19.md with scorecard table"
  - item: "per-method verdict {SURVIVES|NULL|DESCRIPTIVE}"
    status: done
    note: "scorecard + per-section verdicts in report"
  - item: "idea-register updated for survivors"
    status: done
    note: "perm-entropy-vol-regime + xau-ar-surprise-reversal entries added"
  - item: "explicit 'which method earned its keep' summary"
    status: done
    note: "dedicated report section"
  - item: "reuse existing CSVs, no new harvests, ~10min runtime, gitignore data/"
    status: done
    note: "tier symlinks + regenerated breadth only; outputs gitignored; run 45s"

lessons:
- Adams-MacKay BOCPD: the changepoint term must use the PRIOR predictive
  (new segment), not the per-run-length predictive — using the latter
  makes P(r_t=0) collapse to the hazard constant identically. Always
  unit-test on a synthetic step change before trusting cp_prob.
- con01 dispatch worktrees have no numpy/pandas in system python —
  `python3 -m venv .venv && pip install numpy pandas scipy pyyaml
  PyWavelets statsmodels` works fine (~1min, network available).
- pywt.swt requires len(x) % 2**level == 0 — trim the tail; coeffs are
  ordered coarsest-first so detail level j = level - i.
- CUSUM constants drafted from intuition (k=0.005/h=0.05) gave ~4d
  alarm spacing vs the stated ~60d intent — always measure alarm
  spacing on real data before locking prereg constants.
- BOCPD on daily returns is far more conservative than 2% zigzag legs
  (0/68 recall): they detect different objects — vol/mean regime
  shifts vs price-reversal pivots. Don't expect CPD to reproduce
  zigzag validation sets.
