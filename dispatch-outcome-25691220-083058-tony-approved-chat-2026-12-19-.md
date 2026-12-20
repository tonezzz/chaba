# Dispatch outcome — lab-signal-processing-sweep (attempt 3, conflict-resolution run)

## What was done

This session did NOT re-run the science — attempt 2 (con01,
`dispatch/20261219-210744-tony-approved-chat-2026-12-19-`) had already
delivered the full sweep but merge-sweep held it on a conflict in
`docs/ssot/idea-register.yml` plus a test-gate failure
(`test_meta_json_also_recovers`, unrelated board test). Tony answered
the merge-conflict request: "resolve — let devin resolve the conflict
and land it".

Work this session:

1. Fetched `origin/dispatch/20261219-210744-...` (4 commits:
   prereg `02e54fc`, scorer+calibration `0be63d6`, results `ac225a2`,
   outcome doc `db967b8`) and cherry-picked all four onto this
   dispatch branch — linear history per repo convention.
2. Resolved the `idea-register.yml` conflict as a **union merge**:
   kept master's newer entries (`set-breadth-momentum-nb10`,
   `corporate-political-event-classes`, `news-event-chatter-car`,
   `news-event-promoted-car` with its 2026-12-20 screens finding,
   `breadth-divergence-retest` experiment count) AND the incoming
   `perm-entropy-vol-regime` + `xau-ar-surprise-reversal` idea entries
   + `signal-sweep` experiment count. Git had interleaved the
   identical YAML tails (`confirms/contradicts/invalidates/
   revisit_after`); resolved by reconstructing both complete entries.
   YAML re-validated (pre-commit SSOT gate passed).
3. Fixed a latent YAML syntax error in the cherry-picked jobs file
   (`docs/ssot/jobs/lab/2026-12-19-signal-processing-sweep.yml`):
   `followups:` items contained `: ` and parsed as mappings — quoted
   them. (This is likely part of why the original merge was held.)
4. **Re-verified the science on tony-dell**: built
   `experiments/fdi-sector-impact/.venv` (uv, py3.12 — system python
   is 3.14 and PyWavelets has no cp314 wheels; package name is
   `PyWavelets` not `pywt`), symlinked the shared data tier + copied
   `set_breadth_daily.csv` from the exec checkout (regenerated there
   2026-12-20 07:24 by the canonical producer), and re-ran
   `signal_sweep.py` full B=1000. All headline numbers reproduce
   exactly: S1 XAUUSD F5 reversal p_less=0.017; S1 SET50 F21
   continuation p_greater=0.011; S4 SET50 vol p=0.001/0.002;
   S2 breaks USDTHB=1/XAU=3/SET50=2; S3 alarms 48/26/38.

Commits on this branch: `110ca86` (prereg), `7f866cd` (scorer),
`3ee4317` (results+register+report+jobs trail), `adfcbc3` (attempt-2
outcome doc), plus this session's outcome commit.

## Results recap (full detail in docs/reports/signal-sweep-2026-12-19.md)

| method | verdict |
|---|---|
| S1 AR-surprise | XAUUSD F5 reversal SURVIVES weak (p=0.017, fails Bonferroni); SET50 continuation-sign NULL per prereg; USDTHB NULL |
| S2 BOCPD legs | NULL drift (n=1–3 breaks); CPD finds 0/68 manual zigzag legs — different object; USDTHB 2025-12-29 break ~8mo before documented 2026 leg |
| S3 CUSUM breadth | NULL — timing-lift p=0.63 |
| S4 permutation entropy | SET50 low-PE→fwd-vol SURVIVES (p=0.001/0.002, era-stable, Bonferroni-clean) |
| S5 wavelet atlas | DESCRIPTIVE scale atlas |
| S6 spectral | NULL — best p=0.007 fails era-consistency |

**Which earned its keep:** S4 (regime-covariate candidate), S5
(reference atlas), S2 partial (descriptive regime tool). S1/S3/S6 NULL.

## How to verify

- `git log --oneline origin/master..HEAD` shows the 4 cherry-picked
  commits + this outcome.
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/idea-register.yml'))"`
  and same for the jobs file — both parse.
- Scorer reproduction: `cd experiments/fdi-sector-impact &&
  .venv/bin/python research/signal_sweep.py` (~45s, B=1000, seed=7)
  — re-run this session on tony-dell, summary JSON matches report.
- Prereg-before-scoring order preserved: `02e54fc` → `0be63d6` →
  `ac225a2`.

## Notes

- The earlier merge also hit `test_claim_cycle_races.py::
  test_meta_json_also_recovers` — a board test unrelated to this
  diff; not addressed here (out of scope; flag if it recurs).
- `experiments/gold-thb-usd-causality/data/` in this worktree is a
  symlink-forest onto `$DATA_DIR` plus the breadth CSV copied from
  `~/CascadeProjects/chaba` exec checkout — all gitignored, no repo
  pollution.
- Prior attempt's `dispatch-outcome-20261219-210744-...md` is kept as
  the science record; this file is the landing record.

spec_coverage:
  - item: "Pre-register ALL in research/signal_sweep.yml BEFORE scoring"
    status: done
    note: "prereg commit 110ca86 (was 02e54fc) precedes scorer 7f866cd and results 3ee4317"
  - item: "S1 residual-surprise -> forward returns"
    status: done
    note: "AR(5) rolling-OLS surprise, 3 series x 2 horizons, quintile spreads + label-permutation placebo; reproduced this session"
  - item: "S2 BOCPD legs + validation vs usd-thb-deep-legs + breaks->fwd table"
    status: done
    note: "real Adams-MacKay BOCPD NIG; timestamped breaks CSVs + report; zigzag recall 0/68 documented; drift NULL"
  - item: "S3 CUSUM on breadth timing-lift vs B2a/turns"
    status: done
    note: "h=0.50/0.60 calibrated constants, block-permutation placebo, B2a reference; NULL p=0.63"
  - item: "S4 permutation entropy regime"
    status: done
    note: "m=3 tau=1 60d rolling; SET50 low-PE->fwd-vol SURVIVES p=0.001/0.002 era-stable; register entry added"
  - item: "S5 wavelet timescale map / scale atlas"
    status: done
    note: "pywt.swt db4 L1-8 DESCRIPTIVE atlas in report"
  - item: "S6 spectral/cyclic Lomb-Scargle or FFT + permutation null"
    status: done
    note: "FFT periodogram + 21d-block permutation null B=1000; NULL"
  - item: "METHOD numpy/scipy/pandas, check .venv, document approximations"
    status: done
    note: "venv rebuilt this session (uv py3.12 + PyWavelets); approximations documented in report/prereg"
  - item: "All results to docs/reports/signal-sweep-<date>.md + scorecard"
    status: done
    note: "docs/reports/signal-sweep-2026-12-19.md with scorecard"
  - item: "per-method verdict {SURVIVES|NULL|DESCRIPTIVE}"
    status: done
    note: "scorecard + per-section verdicts"
  - item: "idea-register updated for survivors"
    status: done
    note: "perm-entropy-vol-regime + xau-ar-surprise-reversal entries union-merged into current register"
  - item: "explicit 'which method earned its keep' summary"
    status: done
    note: "report section + jobs trail verdict"
  - item: "reuse existing CSVs, no new harvests, ~10min runtime, gitignore data/"
    status: done
    note: "tier symlinks + canonical breadth CSV; outputs gitignored; run ~1min"
  - item: "merge-conflict resolution (Tony's answered request)"
    status: done
    note: "idea-register.yml union-merged, jobs YAML quoting fixed, SSOT gate passed"

lessons:
- PyWavelets on python 3.14: no cp314 wheels — `uv venv --python
  3.12` + `uv pip install PyWavelets` (package name is PyWavelets,
  import is pywt) is the fast path on tony-dell.
- idea-register.yml union merges: both sides append `- id:` entries at
  the same anchor and share identical YAML tails — git interleaves
  them; resolve by reconstructing each entry completely rather than
  picking sides.
- List items containing `: ` in docs/ssot/jobs/*.yml must be quoted —
  the pre-commit YAML gate fails the whole cherry-pick otherwise.
- `cp -as SRC/. DST/` builds a symlink forest but exits 1 on
  pre-existing files — check the needed paths afterwards, don't trust
  the exit code.
