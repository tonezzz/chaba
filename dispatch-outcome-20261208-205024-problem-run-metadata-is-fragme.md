# dispatch outcome — job-run-metadata-unified-sink (2026-12-08)

## What I found

This card's full spec was already shipped — split across two merged PRs:

- **Phase A** (this card, commit 1d07a2c / PR #332+#334+#335):
  `scripts/ops/job-emit.py` envelope emitter, `emit_run`/`emit_metrics`/
  `emit_metrics_from` manifest keys, ExecStopPost wiring in
  `scripts/render-jobs.py`, ansible-ledger bridge (`kind=ansible-run`
  envelopes), MDDB `job-runs` mirror, 3-job pilot.
- **Phases B/C** (successor card `job-run-metadata-rollout-distill`,
  verified 2026-12-07): `emit_run: true` fleet-wide, `emit_metrics` on
  stats-writing jobs, `scripts/lib/jobruns.py` + `scripts/ops/job-runs.py`
  agent query door, `scripts/ops/job-run-distill.py` daily regression
  job, `scripts/fleet-jobs-report.py` reads MDDB job-runs as primary.
  Trail doc: `docs/ssot/jobs/ops/2026-12-07-job-run-metadata-rollout.yml`.

Spec deviations already decided upstream: per-host
`~/var/chaba/reports/job-runs.jsonl` is deliberately NOT git-tracked
(multi-host append would merge-conflict); MDDB `job-runs` is the
fleet-shared store. `timeline.jsonl` is a different namespace — no
subsumption (documented in the trail doc).

## Residual gap found + fixed

The 7 `superseded-branch-audit` host entries (added 2026-12-05) were the
ONLY ssot.jobs.yml jobs missing `emit_run` — post-rollout manifest
additions aren't covered by any gate. Wired `emit_run: true` +
`emit_metrics` (`summary.repos/refs/errors/classes` from
`%h/CascadeProjects/chaba/reports/branch-audit/latest.json`) on all 7
hosts and regenerated the 7 `.service` units (ExecStopPost verified on
each). 435/435 jobs now emit.

## Pre-existing drift noticed (NOT committed — owned by render-drift lane)

`systemd/generated/` on master is stale vs renderer+manifest:
- `fbd302d8f69` added `RandomizedDelaySec=5min` to render-jobs.py without
  regenerating (~300 `.timer` files lack the jitter line).
- `gold-thb-usd-lab.service` exec on master is stale (missing
  collect_intraday/intraday/collect_gld/load_bars/benchmark steps).
- ~48 never-rendered unit files for jobs added since last regen
  (nest-orphan-reaper, immich-slip-watch, chaba-repeat-asks-sync,
  cot-collector, gmail-mail-archive, ...).
- `docs/ssot/generated/jobs.*.yml` catalogs stale for the same reason.

I reverted all of it from this commit to keep the diff surgical; a full
`render-jobs.py` + `render-jobs-catalog.py` regen is the fix whenever
the drift lane picks it up (also clears the new
`jobs.tony_dell.yml` 433-line bloat warning the pre-commit SSOT gate
flags once catalogs regen).

## Result / verify

- Commit on `dispatch/20261208-205024-problem-run-metadata-is-fragme`:
  ssot.jobs.yml + 7 rendered `.service` files.
- `python3 scripts/render-jobs.py --check` → `OK 435 jobs, 8 hosts`.
- `grep ExecStopPost systemd/generated/<host>/superseded-branch-audit.service`
  → job-emit hook present on all 7 hosts.
- Post-merge rollout (standard): repo-sync each exec checkout, then
  `render-jobs.py --host <h> --install` per host — units install is the
  gated host-mutation step, not done here.
- Live check after install: `python3 scripts/ops/job-runs.py last
  superseded-branch-audit` once the Sun 06:30 run fires.

lessons:
- ssot.jobs.yml has NO gate enforcing emit_run on new jobs — the
  superseded-branch-audit entries (added post-rollout) silently lacked
  it. A render-jobs --check assertion ("every dispatch:systemd job has
  emit_run") would close the class; candidate for the drift-gate lane.
- render-jobs.py output drifts whenever the renderer or manifest exec
  lines change without a regen commit — check `git status` after ANY
  ssot.jobs.yml edit and expect ~300-file diffs; decide up-front whether
  to land the regen or revert it.
- The pre-commit SSOT-optimize gate rewrites
  reports/SSOT_OPTIMIZATION_WARNINGS.json as a side effect even on a
  failed commit — restore it if you're not accepting the new baseline.
- This worktree was 76 commits behind origin/master at session start —
  generated-tree diffs computed here may already be stale vs master;
  prefer surgical commits over full regens on stale bases.
