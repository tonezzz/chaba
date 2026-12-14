# dispatch-outcome — job-run-distill-mddb-scan-fix (attempt 3, con01)

## What I found

The core fix was **already merged** to origin/master before this
attempt: merge-sweep landed `5100efb6` (dispatch
`20261213-175105-job-run-distill-add-ts-meta-se` from tony-dell) at
2026-12-13 18:25. Verified present in this worktree:

- `scripts/ops/job-emit.py` `_mirror_mddb` stamps `meta.ts = ts_end`
  normalized to UTC on every job-run doc.
- `scripts/lib/jobruns.py` `fetch_runs(since=...)` pushes
  `filter={ts:{gte:<UTC ISO>}}` server-side; client-side `ts_end`
  check remains for pre-meta docs.
- `docs/ssot/infrastructure/ssot.mddb-retention.yml` declares the
  job-runs sweep on the cms bank (:11027), `ts_key: ts`, 30d,
  `path: auto`.
- `scripts/ops/job-run-distill.py` skips all board writes on an empty
  window (ts-meta transition guard).

The previous attempt's **uncommitted extras were lost** in the
dirty-worktree sweep (8 files, salvage covers committed HEAD only):
the 18:07 comms promised an X-Total-Count truncation warning and
explicit newest-first sort. I re-applied them (below).

## Why this morning's scheduled run failed (root cause — not the scan)

`job-run-distill.service` on idc03 failed 2026-12-14 06:27 with
exit-code: all 6 MDDB `/v1/search` attempts timed out AND the emit
mirror timed out. Journal forensics show a **fleet-wide mddb-cms
accept-queue wedge** on idc03 (~03:0x → ~09:26 manual restart): every
job-emit to `:11027` logged `mddb_error: URLError timed out` from
~05:50. This is the same incident class carded as
`mddb-cms-wedge-healthcheck` — a same-day dispatch already installed
`mddb-cms-wedge-watchdog` (2-min `/health` probe + gated auto-restart,
verified live: probes returning 200 every 2min). Full forensics:
`docs/ssot/jobs/mddb/2026-12-14-cms-wedge-watchdog.yml`.

## What I changed (commit 45d234cf7bc on this dispatch branch)

- `scripts/lib/mddb_http.py` — `post()` gains `hdrs=None` out-param
  capturing response headers (same pattern as
  `scripts/device-telemetry/prune.py`).
- `scripts/lib/jobruns.py` `iter_docs` — filtered fetches now send
  `sort=updatedAt, asc=false` so a MAX_PAGES=40 ceiling keeps the
  NEWEST in-window docs rather than a key-order slice (key order
  groups by job_id — a cap hit would silently drop whole jobs
  alphabetically; the 14d window will exceed 40k ts-meta docs within
  ~2 weeks at ~6.5k/day inflow). Unfiltered scans keep key order.
  Truncation is now loud: stderr warning when `X-Total-Count` shows
  unfetched docs, or when the header is absent and the last page was
  full. Verified against mddb-fork source
  (`services/mddbd/search_documents.go`): sort ∈
  {addedAt,updatedAt,key}, `asc` omitted == descending, and
  `liveDocs` materializes the whole matched set per page — the filter
  bounds results, not per-request scan cost.
- `tests/ops/test_jobruns.py` — +3 tests pinning the sort/filter body
  and both truncation-warning paths. **32 tests pass**
  (`test_jobruns.py`, `test_job_emit.py`, `test_mddb_http_retry.py`).

## Verification (done-condition)

Spec said "host tony-dell, repo mddb-fork" — spec-enrich boilerplate;
the job is declared `host: idc03` in `ssot.jobs.yml` and mddb-fork is
the server repo (verified source + live 2.19.14 at
`100.102.134.91:11027`). Verified on the real host:

- `systemctl --user start job-run-distill.service` on idc03 at
  13:37:09 → finished 13:37:25 (+07): **rc=0, service_result=success,
  duration_s=14.0**, emit `"mddb": "mddb 200"`.
- Journal: `6809 run(s) in 14.0d window, 9 finding group(s)` — the job
  created 9 real regression cards (e.g. `tony-dell-mcp-health` 31-run
  rc-streak, `gmail-mail-watch` 16-streak), 1 recovered, 1 auto-closed.
  That is its designed board output, not a side effect.
- From this worktree: `fetch_runs(since=2h)` → 2784 envelopes in
  **6.9s**; earlier `stats --since 24h` → 6701 runs/238 jobs in ~30s.
  Direct probe: `filter={ts:{gte}}` returned `X-Total-Count: 6761`
  instantly. vs the old ~55-80s/page × 40 pages ≈ 40-55min full scan —
  **no full-scan overhead remains**.
- The run's own envelope is in MDDB with `meta.ts` (visible to filtered
  reads) — the ts-meta transition is closed organically.

Trail doc: `docs/ssot/jobs/ops/2026-12-14-job-run-distill-scan-fix-verify.yml`.

## Residual notes

- The "14d window" currently holds only ~19h of ts-meta docs (meta.ts
  rollout post-dates the merge); streak/baseline detection rebuilds
  organically over days — documented in `jobruns.py`. No backfill per
  the card.
- Per-page cost is still O(collection) server-side (`liveDocs`
  materializes all live docs before paging); the 30d retention sweep
  bounds growth. If latency matters again the lever is fewer/bigger
  pages or keyset — out of scope.

lessons:
- merge-sweep can merge a dispatch branch while the card stays unverified — always `git merge-base --is-ancestor` the merge commit before re-doing work; the real remaining delta may be only the lost dirty files.
- devin-dispatch units run `systemctl --user start` synchronously — a oneshot job blocks the ssh call until done; poll `is-active`/journal instead of assuming the start failed on timeout.
- job-run-distill's 06:27 failure looked like a scan regression but was the mddb-cms accept-queue wedge — fleet-wide `mddb_error` timeouts in sibling job emits are the tell; check journal breadth before blaming the changed code.
- mddb /v1/search `asc` defaults to false (descending); `sort` accepts only addedAt|updatedAt|key — anything else silently keeps key order.
- X-Total-Count is exposed on /v1/search responses (mddb >= 2.18) — cheap truncation detector for offset-paged scans.
