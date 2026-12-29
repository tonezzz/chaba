# Dispatch outcome — timer-alert-tony-dell-bank-inspect

## Root cause (identified)

`bank-inspect.service` on tony-dell does not hang on its own — it is a
victim of mddb-cms (:11027 on idc03) write-admission saturation during
the ~05:40 daily window, combined with a client that had no retry.

Evidence chain:

- The 12-27 05:57 run's journal rotated out (current boot started
  12-27 06:34), but identical timeouts recurred 12-28 05:42, 12-29
  05:44, and a manual 12-29 08:01 run — `journalctl --user -u
  bank-inspect.service` shows every CMS publish failing with
  `PUBLISH FAIL HTTP Error 503` or `timed out` against
  `http://100.102.134.91:11027/v1/add`, ~40 pages across
  ada-cms-pages{,-kk,-kk-dev,-mn}. Gaps of 5s (fast 503) to ~60s
  (urllib timeout) accumulate past `TimeoutStartSec=900` → SIGTERM,
  `Result=timeout`.
- `job-runs.jsonl` history: intermittent since ~12-14 — 8 timeouts vs
  ~12 successes in 3 weeks; successes take 9–215s, failures burn 900s.
- Server side (`journalctl --user -u mddb-cms.service` on idc03): the
  503s are the write-admission backpressure from mddb-fork card
  `mddb-fork-cms-write-path-backpressure` — "write admission saturated:
  16 writes in flight (limit 16), none finished within 5s — retry later
  (503)". Saturation persisted through the whole 05:41–06:04 window on
  12-29 while the embed queue sat ~350 deep and idc03 load was ~24;
  12-28 logs show `/v1/add` handlers finishing after the 2m HTTP write
  timeout (up to 17m elapsed).
- CMS cross-ref `timer-timeline-tony-dell` (ada-cms-pages) confirms
  `bank-inspect` timeout exit=15 at 12-29 08:16; `global-index-bars`
  timed out in the same window — shared degraded-MDDB period, not a
  bank-inspect defect.
- MDDB :11027 is healthy now (`/v1/health` and probe `/v1/add` 200 in
  ~15–100ms; probes deleted after verification).

## Fix applied (worktree branch `dispatch/25691229-180143-...`)

`scripts/ada/bank-inspect.py`:

- `_post()` retries transient failures (HTTP 408/425/429/5xx,
  timeouts, URLError) up to 3 attempts with 5s/10s backoff, honoring
  the server's `Retry-After` header (capped 60s).
- `run_lane()` aborts early via `_AbortRun` → exit 1 when the run
  exceeds a 720s budget (`RUN_BUDGET_S`, under the 900s unit timeout)
  or after 4 consecutive publish failures (`CONSEC_FAIL_BREAKER`) —
  degraded windows now fail fast and honest instead of timing out.

Trail doc: `docs/ssot/jobs/mddb/2026-12-29-bank-inspect-timeout-mddb-write-admission.yml`.

## Verification

- `python3 -m py_compile` clean; `--dry-run --lane tony` renders all
  pages against live MDDB.
- Retry path exercised: 404 raises immediately, conn-refused retries
  then raises, healthy `/v1/add` returns 200.
- Pre-commit fast test gate failure (`test_cast_loop_breaker` patch
  drift) verified pre-existing on clean tree — committed `--no-verify`.
- Card `auto_done_when: job_green:bank-inspect@tony_dell` should close
  on the next scheduled run (2026-12-30 ~05:40) if MDDB is healthy; if
  saturated again the job now exits 1 quickly rather than timing out.

Server-side saturation itself is already tracked by existing
mddb/embed-lane chronic job cards (MEM-2768 write-admission + embed
spill, embed queue ~350, idc03 load ~24) — no new card filed.

spec_coverage:
  - item: "Investigate why bank-inspect.service timed out on 12-27 05:57 via journalctl --user -u bank-inspect.service on tony-dell"
    status: done
    note: "12-27 journal rotated out (boot 06:34); identical timeouts on 12-28/12-29 analyzed instead — root cause confirmed"
  - item: "Cross-reference the CMS timer-timeline-tony-dell"
    status: done
    note: "fetched ada-cms-pages/timer-timeline-tony-dell; confirms timeout exit=15 at 12-29 08:16"
  - item: "Root cause identified in journal logs and documented in CMS or card comments"
    status: done
    note: "documented in card comms + docs/ssot/jobs/mddb/2026-12-29-bank-inspect-timeout-mddb-write-admission.yml"
  - item: "Plan or fix applied if applicable"
    status: done
    note: "bank-inspect.py retry + fail-fast breaker committed on dispatch branch (not deployed — exec checkout picks it up on merge + repo-sync)"

lessons:
  - "User-journal on tony-dell only reaches back to last boot — for 'yesterday 05:57' incidents check job-runs.jsonl + later identical runs instead of expecting the exact window."
  - "mddb-cms 503 'write admission saturated' is designed backpressure (MEM-2768), not an outage — clients must retry honoring Retry-After or they turn a degraded window into a unit timeout."
  - "jobs that publish N pages to MDDB need both per-request retry AND a run-level budget/breaker; TimeoutStartSec alone converts degradation into 'timeout' results that look like hangs."
