# Dispatch outcome — gold-jump-hazard-daily (OPS-2309)

Card: `gold-jump-hazard-daily` — attempt 2 (attempt 1 on tony-macbook
died at the commit step; its work product survived as scratch on
tony-dell and was adopted).

## What changed (commit c8d2d122d6a on dispatch/20261213-160921-...)

1. `experiments/gold-thb-usd-causality/research/jump_hazard.py`
   (164-line delta vs master) — generalized `--label {up,dn,abs2}`
   (default `up`). All three label families were already computed for
   base rates; `--label` selects which one the walk-forward models and
   which output files are written, so `jump_hazard_{up,dn,abs2}.csv`,
   `jump_hazard_report_{label}.json`, and
   `jump_hazard_preds_{label}_{set}_h{h}_{model}.csv` coexist.
   Daily-mode properties:
   - `walk_forward`/`lr_walk_contribs` emit predictions for EVERY test
     day including the trailing h days whose labels are not yet
     observable (old `valid=~isnan(yte)` mask silently dropped the
     newest h days — fatal for "daily" scoring). Eval metrics unchanged:
     decile lift/Brier dropna on the label downstream.
   - preds ckpts extend incrementally: existing ckpt is extended by
     refitting only from the month of its last covered date onward
     (monthly walk-forward refits are deterministic → idempotent).
   - sticky `primary_choice`: once a report exists its choice is kept
     so the accumulating CSV doesn't silently swap model definitions
     mid-series (`model_h{h}` columns record the choice per run).
   - dn event study uses `nsmallest` returns; abs2 uses `|xau_ret|`
     nlargest.

   NOTE: the adopted file is byte-identical (md5-verified) to
   `tony-dell:~/gold-jump-daily/jump_hazard.py`, the proven scratch the
   prior attempt left running — it was already executing the up-label
   bootstrap when found.

2. `docs/ssot/infrastructure/ssot.jobs.yml` — `gold-thb-usd-lab`
   (06:30 chain, tony_dell) gained three tail steps:
   `research/jump_hazard.py --label up|dn|abs2`, each `|| true`,
   logging to `~/gold-eval/jump-hazard.log`; note documents the
   accumulation purpose + observational-only scope.

3. `systemd/generated/tony_dell/gold-thb-usd-lab.service` —
   regenerated via `scripts/render-jobs.py --host tony_dell` (diff
   touches only this unit's ExecStart). Unit install flows through the
   normal jobs-units-converge path after merge + exec-checkout sync —
   nothing deployed by hand.

4. `docs/ssot/jobs/experiments/2026-12-13-gold-jump-hazard-daily.yml` —
   runbook/verification trail.

## Verified live (tony-dell exec checkout, real data/)

- up bootstrap 16:12–16:18 (~6min): `jump_hazard_up.csv` 5,451 rows
  through 2026-12-11, p/score/model/contrib populated on the
  label-NaN tail (e.g. 12-10 h1 score 0.90, h5 0.73 — elevated hazard
  visible in the accumulating series). Primary: h1=A_gold_local|lr,
  h5=B_credit_fred|lr.
- dn + abs2 bootstraps run in parallel (~20min under contention):
  `jump_hazard_{dn,abs2}.csv` + reports + 12 ckpts each. dn primary
  B_credit_fred|lr both horizons; abs2 h1=A_gold_local|lr,
  h5=AB_combined|lr.
- Incremental re-run (`--label up`, the exact daily path): all 12
  ckpts `[ckpt+] 5451 old + 10 new preds`, outputs rewritten, metrics
  reproduce OPS-2300 findings (h5 B_credit_fred|lr lift 4.078,
  Brier 0.0553). Runtime ~2-4min/label → ~10min for all three inside
  the job's 1h timeout.
- `render-jobs.py --check`: OK (476 jobs, 8 hosts). Pre-commit SSOT
  validation passed.

## Scope guard

Observational only — no score_window gates, paper_trade ledgers, or
alert slots touched. The accumulating `jump_hazard_{up,dn,abs2}.csv`
series is the ~30-60d live-evidence clock gating any future alert
decision (prior verdict: informational slot only; alert on
score≥0.90 sustained ≥2d, h5).

## How to verify

- Repo: `git show c8d2d122d6a` — 4 files.
- Live artifacts on tony-dell:
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/jump_hazard_{up,dn,abs2}.csv`
  + `jump_hazard_report_{label}.json` + `jump_hazard_preds_{label}_*.csv`.
- First chain-fired run: next 06:30 after merge → exec-checkout sync →
  jobs-units-converge. Log: `~/gold-eval/jump-hazard.log`.
- Manual rerun: `cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
  && .venv/bin/python research/jump_hazard.py --label <up|dn|abs2>
  --data data/` (incremental — seconds of fitting after ckpts exist).

lessons:
- Check tony-dell `~/*gold-jump*/` scratch dirs before rewriting —
  attempt-1 "failed" only at git-commit; its 888-line generalized
  script was already running live. Prior-attempt work often survives
  outside the worktree.
- Card comms via board-api truncate at 500 chars — the "DETAILED SPEC"
  comm cut off mid-sentence; brief + scratch code carried the real spec.
- `bash -c 'cd X && nohup A & nohup B &'` binds `cd` only to the first
  backgrounded pipeline — second nohup ran in $HOME and died. Use
  absolute paths or one ssh call per background job.
- Eval-vs-live asymmetry: walk-forward's `valid=~isnan(yte)` mask is
  correct for scoring but wrong for daily prediction — predict all
  test days, let metrics dropna downstream.
- ssh+nohup hangs the exec channel unless ALL fds are redirected
  (`>log 2>&1 </dev/null &`) — the tool call backgrounds at 10s.
