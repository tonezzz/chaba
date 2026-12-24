# dispatch outcome — job-run-metadata-rollout-distill (attempt 2)

## What happened

Attempt 1 (branch `dispatch/20261207-122545-successor-to-job-run-metadata-`,
commit `358d17b661a`) had already implemented the full phase B/C scope but
merge-sweep could not land it: master moved ~189 commits and conflicted in
`ssot.jobs.yml` + 14 rendered units. Tony answered the merge-conflict
request: "resolve — let devin resolve the conflict and land it".

This attempt cherry-picked the prior work onto current master and resolved
the conflicts:

- `docs/ssot/infrastructure/ssot.jobs.yml` — resolved via text-level 3-way
  merge (`git merge-file` ours/base/theirs): single conflict hunk at EOF
  where both sides appended jobs. Kept master's new jobs
  (`chrome-sw-cache-gc` x2, `pm25-air-lab`) AND `job-run-distill`; added
  `emit_run: true` to the new jobs. Result: **396/396 jobs emit_run:true**,
  16 job entries with `emit_metrics` (+2 more added this attempt, below).
- `systemd/generated/**` + `docs/ssot/generated/**` — fully regenerated with
  `scripts/render-jobs.py` + `scripts/render-jobs-catalog.py` instead of
  hand-merging rendered files. Regeneration also landed `pm25-air-lab`'s
  never-rendered units (latent drift on master).
- Added `emit_metrics` to `chrome-sw-cache-gc` (tony_dell + tony_omen): it
  landed on master after the old branch was cut and writes
  `reports/chrome-sw-cache-gc/latest.json` + `stats.jsonl` — qualifies under
  the spec's "jobs that emit stats.jsonl" rule. `pm25-air-lab` writes only a
  wikitext brief — emit_run only, correctly skipped.

## Delivered (from attempt 1, re-verified here)

1. **Fleet rollout** — `emit_run: true` on all 396 ssot.jobs.yml jobs (all
   `dispatch: systemd`; ExecStopPost covers every oneshot `.service`).
   Verified: all 388 rendered `.service` files carry `ExecStopPost`; no
   non-oneshot service units exist in the generated tree.
2. **Collector** — `scripts/fleet-jobs-report.py` reads MDDB `job-runs`
   (24h window, per-host runs/failures + failure rows) as primary source;
   timer-timeline rollup remains the declared-vs-observed fallback.
3. **Distill** — `scripts/ops/job-run-distill.py` declared as daily
   `job-run-distill@idc03` (06:20 +07): rc-streak >=3 and slowdown >2x
   median baseline file one `jobrun-regress-<job>-<host>` review card per
   pair, signature-deduped, auto-close on green.
4. **Inject** — `scripts/lib/jobruns.py` (shared MDDB client) +
   `scripts/ops/job-runs.py` agent query door (`list`/`last`/`stats`);
   `last` is the skip-if-fresh primitive.
5. **timeline.jsonl wrinkle** — documented decision in
   `docs/ssot/jobs/ops/2026-12-07-job-run-metadata-rollout.yml` and the
   jobruns.py docstring: job-runs does NOT subsume timeline.jsonl
   (different producers/schemas/consumers; collectors read each for its
   own contract).

## Verified

- `python3 scripts/render-jobs.py --check` → OK 396 jobs, 8 hosts
- `pytest tests/test_fleet_jobs_report.py tests/ops/test_render_jobs.py
  tests/ops/test_job_emit.py tests/ops/test_jobruns.py
  tests/ops/test_job_dispatcher.py` → **75 passed**
- Live MDDB: `scripts/ops/job-runs.py stats --since 72h` → 10 envelopes
  across 5 jobs (pilot + ansible-ledger bridge kinds both present)
- `scripts/ops/job-run-distill.py --days 3 --dry-run` → clean, 0 findings
- `git status` clean; 4 commits on
  `dispatch/20261207-141232-successor-to-job-run-metadata-`

## Post-merge rollout (standard, not done here)

Merge → each host's `chaba-repo-sync.timer` pulls →
`render-jobs.py --host <h> --install` per host (or the usual install
lane). `job-run-distill@idc03` is declare+render only until installed.
Envelope volume estimate ~2-3k docs/day; jobruns.py scan cap is 40k docs
— see trail doc `scale_notes` for the ceiling plan.

lessons:
- For manifest-driven generated trees, resolve the SOURCE manifest conflict then regenerate ALL outputs — never hand-merge `systemd/generated/**`; regeneration also surfaces latent never-rendered drift (pm25-air-lab units were missing on master).
- `git merge-file -p ours base theirs` gives a clean text-level 3-way merge for YAML with comments where `git cherry-pick` leaves the worktree file at "ours" with no markers — check `git ls-files -u` stages when a UU file shows no conflict hunks.
- New jobs landing on master between dispatch attempts silently miss emit_metrics review — diff job sets base-vs-tip before landing a fleet-wide manifest rollout.
