# Dispatch outcome — edge-exhaust-mom6-pit-verify (OPS-2538)

## What was done

Picked up a partially-completed card: a prior session had already run
the stress suite and posted a RETIRE verdict comm, but left no report,
no repo artifact, and no registry trail. This session verified the
work, re-ran it under the job's own venv, added the missing
regime-conditioned *excess* analysis, and landed all deliverables.

- Verified prior artifact `~/set-eval/paper/mom6_stress_2026-12-15.json`
  covers all 5 spec tasks (48-cell perturbation grid, cost sweep,
  walk-forward, regime).
- Wrote reproducible script
  `experiments/gold-thb-usd-causality/research/mom6_pit_stress.py`
  (imports live `run_pit()` unmodified; `--data-dir` for the gitignored
  lab data; research-only, never writes `~/set-eval/paper`).
- Re-ran the full suite under
  `experiments/gold-thb-usd-causality/.venv` (the job's own
  interpreter): reproduces the insample ledger **exactly**
  (+29.67%/Sharpe 0.22/maxdd −43.3% vs bench +24.37%, +5.30pp excess).
  Regenerated artifact → `docs/reports/edge-exhaust/mom6-pit-2026-12-15.json`.
- Added regime-conditioned daily excess (strat−bench) the prior run
  lacked: +26.3pp in bench-up, +17.5pp other, **−32.7pp in bear**
  (dd<−15% & mom≤0); strat −23.4%/yr vs bench −13.4%/yr in bears.
- Report: `docs/reports/edge-exhaust/mom6-pit-2026-12-15.md`.
- Appended stress verdict to `stock-mom6` `execution_notes` in
  `experiments/trading-strategy-eval/strategy-registry.json` (already
  `status: dead`; JSON validated).
- Committed on dispatch branch `145578ec0f5` (4 files). No push.
- Card comms: progress + final DONE comment posted; board request
  raised re: stripping the 3 mom6 legs from `set-factor-paper` job
  (recommended: strip legs, keep `fetch_set_pit_stocks --refresh` —
  sole daily updater of `set_pit_stocks/` that `set-sector-paper`
  depends on). Awaiting Tony's answer — prod change, correctly gated.

## Verdict

**RETIRE — mom6 joins the dead list.** Fails on four independent axes:
(1) perturbation: only the canonical cell of 48 positive (+5.3pp;
median cell −42.2pp); (2) cost: breakeven ≈0.22%/side < realistic SET
friction (0.30%/side → −6.8pp excess); (3) walk-forward: trailing-3y
selection sums −32.6% vs fixed canonical −8.9%; (4) regime: entire net
edge is non-bear, −32.7pp donated in drawdowns. Also fails the
program's deflated-Sharpe bar ~6× (0.22 vs ~1.4 required at N=5).

## Reproduction note for reviewers

The earlier 15:50 artifact reported +30.46%/+6.09pp; this session's
rerun gives +29.67%/+5.30pp = ledger-exact. Uniform ~0.8pp delta
across all cells — interpreter artifact (system pandas 2.3.3 vs job
venv pandas 3.1.2). Walk-forward picks identical under both; no
conclusion changes.

## How to verify

```
cd experiments/gold-thb-usd-causality
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  research/mom6_pit_stress.py \
  --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out /tmp/mom6_stress_verify.json
# canonical cell -> total_ret 29.67, excess 5.30, sharpe 0.22
```

## Lessons

- Dispatch worktrees on tony-dell lack the gitignored lab data
  (`set_pit_stocks/`, `set50.csv`); point `--data-dir` at the exec
  checkout `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`
  (read-only) — no copying needed when running on the same host.
- Always run lab backtests with the experiment's own `.venv` —
  system python3 has pandas 2.3.3 vs venv 3.1.2 and produced a uniform
  ~0.8pp drift across an entire 48-cell grid.
- `sc.members_on()` resolves `set_constituents_pit.csv` relative to
  the importing module, so importing the worktree's `live/` modules
  reads the worktree's (tracked, identical) PIT csv — safe.
- For regime questions, report strategy-minus-bench daily excess, not
  absolute returns — absolute regime returns conflate beta with edge.
- A card comm truncated mid-sentence in the YAML (`the edge ex`) is a
  sign the session died before close-out; check for the report file,
  not just the comm, before assuming done.
