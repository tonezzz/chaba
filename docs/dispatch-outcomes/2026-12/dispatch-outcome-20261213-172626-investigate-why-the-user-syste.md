# Dispatch outcome — timer-alert-idc03-job-run-distill

## What was found

`job-run-distill.service` on idc03 timed out at 2026-12-13 06:34 not because
it hung, but because its work legitimately exceeded the 10-minute
`TimeoutStartSec`:

- The job (`scripts/ops/job-run-distill.py --days 14`) calls
  `jobruns.fetch_runs()`, which does a full-collection offset-paged scan of
  the MDDB `job-runs` collection — up to 40 sequential `POST /v1/search`
  calls at page=1000 (scripts/lib/jobruns.py `iter_docs`, MAX_PAGES=40).
- The 2026-12-12 run (last success) took 8m38s wall / 2.9s CPU and scanned
  exactly 40000 runs — the scan ceiling. The 2026-12-13 run was SIGTERM'd at
  exactly 600s with zero script output, i.e. it died mid-`fetch_runs`.
- Live probe: a single page-0 `job-runs` search took **95.7s**; ~40 such
  pages cannot fit in 10m under load. mddb-cms journal shows an embedding
  backlog that morning (stats queries taking 3.5–4.5min each; a job-runs
  embedding attempt 504'd at 06:35) — and job-runs docs are themselves
  embedding targets, so the distill's output feeds the congestion that
  slows its next run.
- CMS `timer-timeline-idc03` corroborates: `job-run-distill | 12-13 06:34 |
  timeout | 15`.

## Deliverable

- Diagnosis doc committed on this branch:
  `docs/ssot/jobs/ops/2026-12-13-job-run-distill-timeout.yml` (commit
  78e3d544226) — verified evidence, root cause, and fix options A–D.
- Card comms carry the summary; recommendation is option A+D: bump the job's
  `timeout:` in ssot.jobs.yml (10m → 20–30m) + re-render/install now, and
  card a structural fix (server-side time/meta filter for /v1/search, or
  keyset pagination — the known gap documented in jobruns.py's header).

## How to verify

- `journalctl --user -u job-run-distill.service --since "2026-12-13 06:20"`
  on idc03 shows start 06:24:51 → TERM 06:34:51, 3.0s CPU.
- Timing probe: `time curl -X POST http://100.102.134.91:11027/v1/search
  -d '{"collection":"job-runs","query":"","limit":1000,"offset":0}'` on
  idc03 (~95s measured).
- Read the committed yml for the full evidence chain.

lessons:
- job-run-distill's MDDB scan is O(entire job-runs collection) via 40 sequential offset pages; it lives at the edge of its 10m TimeoutStartSec and tips over whenever mddb-cms has an embedding backlog.
- A `result=timeout` with ~0 CPU and no stdout means the unit died inside fetch_runs — check per-page MDDB search latency before suspecting a hang.
- job-runs is itself an mddb embedding target: the distill's own output worsens the congestion that times it out (self-reinforcing).
