# Dispatch outcome — gold-jump-hazard-daily (OPS-2309), attempt 1 (superseded)

Card: `gold-jump-hazard-daily` — this session (dispatch-wt-20261213-160502)
was attempt 1. The runner's stall detector declared it dead at 16:08
(`action.sweep.zero_commit`) and launched attempt 2 (160921) at 16:09.
Attempt 2 found my in-flight scratch work on tony-dell, adopted it
byte-identical, committed `c8d2d122d6a`, and merge-sweep landed
`fce99e37` -> origin/master at 16:32. Card is `done`, verified.

## What this session actually did (the work that shipped)

I independently implemented the full card spec before discovering the
parallel merge — converging on the identical design:

1. `experiments/gold-thb-usd-causality/research/jump_hazard.py` —
   `--label {up,dn,abs2}` generalizing the proven
   `tony-dell:~/gold-jump-spliced/jump_hazard_dn.py` scratch patch:
   per-label ckpts `jump_hazard_preds_{label}_{set}_h{h}_{model}.csv`,
   outputs `jump_hazard_{label}.csv` + `jump_hazard_report_{label}.json`,
   `y_{label}_h{h}` for walk_forward/lr_walk_contribs, dn event study via
   `nsmallest`, abs2 via `|xau_ret|`.

   Plus three additions the card's "accumulates daily" goal requires
   (attempt 2 adopted all three verbatim):
   - predict EVERY walk-forward test day incl. label-NaN trailing h days
     (old `valid=~isnan(yte)` mask meant the newest bar could never be
     scored — fatal for daily hazard CSVs); eval metrics unchanged.
   - incremental prediction ckpts: existing ckpt refit only from the
     month of its first uncovered day (deterministic monthly refits =
     idempotent), so daily runs cost ~feature-recompute + 1 month of fits.
   - sticky `primary_choice` from the prior report so the accumulating
     CSV can't silently swap model definitions mid-series
     (`model_h{1,5}` columns record the choice).

2. Seeded the real data on tony-dell exec checkout
   (`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`):
   all three labels full walk-forward (~6-20min each), producing
   `jump_hazard_{up,dn,abs2}.csv` (5,451 rows thru 2026-12-11),
   reports, and 12 ckpts per label. up: h1=A_gold_local|lr,
   h5=B_credit_fred|lr (lift 4.078 = research baseline). dn/abs2 same
   pattern. These artifacts are what the daily chain now extends.

3. Verified the incremental path live: `--label up` rerun printed
   `[ckpt+] 5451 old + 10 new preds` x12 and rewrote
   `jump_hazard_up.csv` byte-identical (md5 42001076...).

4. `docs/ssot/infrastructure/ssot.jobs.yml` — added the three
   `jump_hazard.py --label` steps to gold-thb-usd-lab's 06:30 chain
   (mine logged to `data/jump_hazard_daily.log`; attempt-2's merged
   version logs to `~/gold-eval/jump-hazard.log` and also regenerated
   `systemd/generated/tony_dell/gold-thb-usd-lab.service` via
   `scripts/render-jobs.py --host tony_dell` — a step I missed).

## Final state of THIS branch

`git reset --hard origin/master` — zero commits ahead. Nothing to merge;
the merged attempt-2 version is functionally identical to mine (only
docstring wording + log path differ). Card comms carries the `no-op:`
marker for merge-sweep's verified gate.

## How to verify

- Merged work: `git show c8d2d122d6a` (4 files) / outcome doc
  `dispatch-outcome-20261213-160921-in-experiments-gold-thb-usd-ca.md`.
- Live artifacts on tony-dell exec checkout `data/`:
  `jump_hazard_{up,dn,abs2}.csv` + `jump_hazard_report_{label}.json` +
  `jump_hazard_preds_{label}_*.csv` — accumulate one row per collect.
- First chain-fired run: next 06:30 after exec-checkout sync pulls
  master; log `~/gold-eval/jump-hazard.log`.

lessons:
- Dispatch stall-detector can kill a healthy long-ssh session (~3min);
  attempt 2 adopted my scratch — leaving runnable work + scratch dirs on
  the target host is what made the rescue lossless. Keep artifacts
  outside the worktree when runs are long.
- Card comms via board-api truncate ~1000 chars — the "DETAILED SPEC"
  comm cut mid-sentence; brief + sibling-card comms + the tony-dell
  scratch patch carried the real spec.
- Parallel same-card dispatches converge: both attempts independently
  chose predict-all + incremental-ckpt + sticky-primary — the design
  constraints of "daily accumulating hazard CSV" force the same answer.
- `systemd/generated/*` units must be regenerated
  (`scripts/render-jobs.py --host <h>`) when ssot.jobs.yml exec changes
  — attempt 1 missed this; attempt 2 caught it.
