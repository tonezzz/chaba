# Dispatch outcome — 2026-12-18 observation: job-run wrapper mddb-error semantics

Card: `job-run-wrapper-marks-successful-jobs-fa-98dc01` (OPS-0062)
Dispatch: attempt 3, executor=devin, host=tony-macbook, task 20261219-135154

## Result: no-op — work already merged and verified

This card was already completed by the prior con01 dispatch
(`dispatch/20261219-132846-2026-12-18-observation-during-`), which merged
`cdfb0a8b` into origin/master at 2026-12-19 13:35 and was auto-closed by
merge-sweep (`verified: true`, column=done). This attempt fired because the
card's lane-stall/park bookkeeping predated that merge.

## Verification performed in this worktree

- `git merge-base --is-ancestor cdfb0a8b HEAD` → true; the merge (job-emit
  changes, ssot.jobs.yml docs, trail doc
  `docs/ssot/jobs/ops/2026-12-19-job-emit-report-semantics.yml`, tests) is in
  this worktree's base.
- `scripts/ops/job-emit.py` confirmed to carry the fix: envelope gains an
  `emit` object `{"jsonl": ..., "mddb": ...}` separating job_ok vs report_ok;
  the MDDB mirror retries with backoff (`JOB_EMIT_MIRROR_RETRY_DELAYS`,
  default 0/5/15s) via `_mirror_mddb_retry`; rc/service_result remain the
  job's own truth.
- `uv run --with pytest --with pyyaml python -m pytest tests/ops/test_job_emit.py -x -q`
  → **11 passed**.

## Caveat found while verifying

`test_manifest_pilot_jobs_emit_run` fails under a bare `uv run --with pytest`
env (no pyyaml): `_manifest_job` swallows `import yaml` failure and returns
`{}`, so the manifest lookup silently misses. Not a product bug — a test-env
gotcha; rerun with `--with pyyaml`.

## Board comms

Posted a `no-op:` comment to the card via the tailnet front
(`https://idc03.taila0626a.ts.net:10000/comment`) — note `127.0.0.1:8787`
refused connections mid-session even though it answered `/cards` minutes
earlier; the tailnet front is the reliable path from this host.

lessons:
- board-api `127.0.0.1:8787` can drop mid-session on dispatch hosts; fall back to `https://idc03.taila0626a.ts.net:10000/<endpoint>` (same paths, no /apps/board-api prefix).
- `scripts/ops/job-emit.py::_manifest_job` returns `{}` when PyYAML is absent — pytest runs need `uv run --with pytest --with pyyaml` or the manifest-dependent tests fail misleadingly.
- A card can sit `column: backlog`/parked for retry while its work is already merged+verified — always check comms for a prior `merge-sweep: merged ... verified` line before implementing.
