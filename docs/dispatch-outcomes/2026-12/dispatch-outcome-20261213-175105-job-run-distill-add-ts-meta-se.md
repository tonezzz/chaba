# dispatch-outcome — job-run-distill-mddb-scan-fix

Card: `job-run-distill-mddb-scan-fix` (OPS-2337, follow-up to
timer-alert-idc03-job-run-distill / OPS-2244)
Branch: `dispatch/20261213-175105-job-run-distill-add-ts-meta-se`
Commit: `e65e2329897` — 8 files, +282/-16
Job doc: `docs/ssot/jobs/mddb/2026-12-13-job-runs-ts-meta-filter.yml`

## What changed

1. **`scripts/ops/job-emit.py`** — `_mirror_mddb` now stamps
   `meta.ts = ts_end` normalized to UTC ISO (`+00:00`) via new
   `_utc_iso()` helper. UTC normalization is required because mddb
   MetaFilter/deleteWhere predicates string-compare meta values — a
   `+07:00` ts_end would sort wrong against `+00:00` cutoffs. Every
   job-runs writer funnels through this one function (systemd
   ExecStopPost emit + ansible-ledger bridge).
2. **`scripts/lib/jobruns.py`** — `fetch_runs(since=...)` sends
   `filter={"ts":{"gte":<UTC ISO>}}` on every `/v1/search` page
   (`iter_docs` gained `meta_filter=`). `since=None` keeps the old
   unfiltered scan; client-side `ts_end` filtering unchanged, and on
   mddb <2.18 the unknown `filter` field is silently ignored (safe
   degradation to the old behavior).
3. **`docs/ssot/infrastructure/ssot.mddb-retention.yml`** — new `cms`
   bank (`:11027`, name matches `ssot.mddb-write-door.yml`
   `mddb_banks.cms`) + `job-runs` sweep: `ts_key: ts`,
   `max_age_days: 30` (~2x the distill's 14d window; covers
   job-runs.py stats 7d / fleet-jobs-report 24h), `path: auto`.
   job-runs carved out of the `not_pruned` cms-collections line.
4. **`scripts/ada/prune-old-docs.py`** — `BANK_URLS` gains `"cms"`
   resolving `MDDB_CMS_URL`/`MDDB_BASE` → `:11027/v1` (first sweep
   ever on the cms bank).
5. **`scripts/ops/job-run-distill.py`** — zero-runs guard: an empty
   fetch window skips ALL board mutations so the ts-meta transition
   gap (reader filters on meta.ts before any emit stamps it) can't
   mass-post RECOVERED comments / auto-close live regression cards.
6. **Tests** — `tests/ops/test_jobruns.py` + `test_job_emit.py` pin
   the filter payload (UTC normalization, no-since → no filter key),
   the `/v1/search` body shape, `_utc_iso` edges, and `meta.ts` in the
   `/v1/add` body.

## Verified

- `pytest tests/ops/test_jobruns.py tests/ops/test_job_emit.py` →
  **23 passed** (uv ephemeral env; no system pytest on tony-macbook).
- Live: `job-runs.py stats --since 24h` → 0 runs in **0.218s**
  (previously ~55-95s/page × up to 40 pages; filter returns instantly
  — correct, no docs carry meta.ts yet).
- Live: `/v1/search` with `filter={ts:{gte}}` on :11027 → `[]` <1s;
  unfiltered page-0 probe still >10s — confirms missing-field docs
  don't match (legacy docs invisible to filtered reads AND sweep).
- Live: `prune-old-docs.py --dry-run --only job-runs` →
  `expired 0, would delete 0 (>30d on ts @…:11027, deleteWhere)` —
  bank resolves, endpoint live.
- `entries()` parse: job-runs → `:11027/v1 ts 30 auto`; all prior
  sweeps unchanged. py_compile clean; SSOT validation passed at
  pre-commit (IP-address warnings are pre-existing file style).

## Known residuals / notes for reviewer

- **~328k pre-change docs have no meta.ts** — permanent bounded
  residue: invisible to filtered reads, unmatched by the sweep
  (missing field fails the predicate). Documented in the sweep note;
  no backfill per card. One-off purge would need export +
  contentMd ts_end parse — only if residue itself becomes a problem.
- **Card item "(4) optional sto…" was truncated at source** (both in
  card YAML and board-api) — likely an optional stop-gap such as a
  TimeoutStartSec bump. Not implemented; flagged in the job doc for
  Tony if he meant something specific.
- `fetch_runs(since=None)` still full-scans (bounded by MAX_PAGES=40k)
  — `job-runs.py last` and ad-hoc queries should pass a window.
  Server-side filter for job_id/host meta was out of card scope.
- First ~day post-deploy the 14d distill window holds only
  post-change docs — thin baselines, fewer (not wrong) findings;
  refills organically.
- Deploy path: merge → chaba-repo-sync (hourly; 15min on idc03/dell)
  → job-emit stamps ts on next runs fleet-wide; prune-old-docs picks
  up the sweep on its next daily 09:30 +07 run automatically (policy
  is loaded from the SSOT file at run time — no unit change needed).

lessons:
- mddb MetaFilter/deleteWhere predicates string-compare meta values —
  always normalize timestamps to UTC ISO (+00:00) before stamping
  meta.ts or building filter cutoffs, or offset-bearing values sort
  wrong across timezones.
- Docs MISSING a meta field never match lt/gt predicates — a ts-keyed
  sweep cannot clean up pre-meta residue; that residue is permanent
  unless a separate export+content-parse purge is run.
- /v1/search `filter` is safe to send unconditionally: honored on
  mddb >=2.18, silently ignored on 2.15.x where client-side checks
  still apply.
- job-run-distill's empty-window case needed an explicit board-write
  guard — "0 runs" is no evidence and would otherwise mass-close
  regression cards during any read-path transition.
