# Dispatch outcome — job-runs-legacy-residue-purge (attempt 2)

Card: `job-runs-legacy-residue-purge` (MEM-1855 follow-up). One-off purge
of ~114k ts-less legacy job-run docs on mddb-cms :11027 — docs written
before meta.ts stamping (~2026-12-13) that the 21d prune-old-docs sweep
can never match and that inflate metaIndexCount/DB size.

Attempt 1 (mn01) built the pipeline and started `--apply`; the
stagnation gate SIGTERM'd it mid-drain. This attempt resumed from its
state, fixed the resume blocker, landed the script in the repo, and
left the drain running detached with an automated straggler pass.

## What changed (committed `936be97e0af` on dispatch branch)

- `scripts/ops/mddb-jobruns-residue-purge.py` — the purge script
  (attempt-1 draft + attempt-2 fixes): filtered `/v1/search` spool
  (`{ts:{exists:false}}`, 3 workers, offset-paged, resumable) ->
  contentMd-envelope `ts_end` classify -> `candidates.jsonl` ->
  `--apply` `/v1/delete-batch` chunks of 500, 1s pacing, retry/backoff,
  resumable via `state.json`; `--apply-where` deleteWhere variant gated
  on zero kept docs; `--card` posts before/after stats to board-api.
- **Resume fixes (why attempt-1's state would have refused):**
  `classify()` now pins `classify_cutoff` from state when `--days`
  matches and `candidates.jsonl` carries only `{key,lang,ts_end}` —
  attempt-1's file embedded run-time `age_days`, so any re-classify
  changed the sha and tripped the `apply_candidates_sha` guard.
- **Live drain signal:** apply now probes filtered `X-Total-Count`
  (pre/mid/post) because `/v1/stats documentCount`/`metaIndexCount` are
  TTL-cached (`MDDB_STATS_TTL=86400` live — verified: a confirmed `/get`
  404 did not move documentCount; already carded
  `mddb-cms-stats-ttl-live-canonical-drift`).
- `tests/mddb/test_jobruns_residue_purge.py` — 10 tests: ts parsing,
  envelope extraction, meta.ts keep-rule, and classify byte-stability
  regression. All pass.
- `docs/ssot/jobs/mddb/2026-12-23-jobruns-legacy-residue-purge.yml` —
  full trail/runbook (spool location, resume mechanics, straggler plan,
  compact handoff, verified state).
- `ssot.mddb-retention.yml` — KNOWN RESIDUE note updated: purge in
  flight, script + backup pointers.

## Live state (verified 22:00 ICT)

- Spool backup: `mn01:~/backups/mddb-cms-jobruns-residue-20261223` —
  112,196 NDJSON lines, `export_verified`, covers exactly the delete
  set (the only docs ever deleted).
- Candidates: 103,674 unique `{key,lang}` — all aged 10–30d at `--days
  10` (spec default 21d yields **zero**: residue is only 10–16d old,
  ts_end 2026-12-07..13; `--days 10` is the spec-sanctioned override).
- Drain: `--apply` resumed at batch 20/208 on mn01 (pid 3077624,
  detached via nohup — survives session end). At last check ~49/208
  batches, cumulative deleted 9,826 + notFound 14,674, **filtered
  ts-less total 87,483 and falling** (~5 docs/s — per-doc bbolt cost on
  the 7GB DB; ETA ~4h for the remainder).
- Straggler pass ARMED: `straggler-pass.sh` on mn01 waits for the main
  apply to exit, then re-spools the remaining ts-less set into a
  SEPARATE backup dir (`...-residue-20261223-stragglers`, never
  overwrites the main rollback) and delete-batches whatever classify
  marks — catches the ~2–10k docs the offset-paged spool skipped, and
  self-heals if the main apply aborts early. Log: `straggler-pass.log`.
- `/v1/compact` does not exist (404) — byte reclaim stays on the
  offline `mddbd -compact-db` lane; weekly `job:mddb-cms-compact`
  (Mon 07:00) picks it up via the size gate. Exact ansible command is
  in the script's apply summary + jobs doc.

## Anomalies found (documented, not blocking)

- **Concurrent reaper:** journal on idc03 shows ~20 orphaned
  `POST /v1/documents:deleteWhere` handlers on mddb-cms 19:44–21:24 ICT
  (each 2–4.5min server-side past the 120s write timeout, OPS-1502
  shape) — ~18k ts-less docs deleted by an UNIDENTIFIED caller before/
  during attempt-1's apply (attempt-1 itself noted "~116k->106k over
  ~2.5h, something else is reaping some"). Not the daily sweep (died
  11:36; `{ts:{lt}}` matches 0 anyway), not attempt-1 (delete-batch
  only), not wedge-watchdog (`/v1/add` canary), not host-logs drain
  (:11026). Caller unattributed — possibly a manual/parallel session;
  same residue class either way. Side effect: ~10k never-spooled docs
  may have been deleted without NDJSON backup lines (same garbage
  class, low value).
- **Offset-paging gap:** the 3-worker search spool skipped ~2–10k
  ts-less docs (filtered total 114,455 vs 103,674 unique candidates) —
  the straggler pass exists for exactly this.
- **deleteWhere `{ts:{lt:21d}}` dryRun matched=0** — expected: no
  meta.ts doc is even 11d old yet (ts stamping began Dec-13; 21d window
  first matches ~Jan-3).

## Verification

- `python3 -m pytest tests/mddb/test_jobruns_residue_purge.py` — 10/10
  pass (incl. classify byte-stability regression for the resume bug).
- Live probes: `/get` on deleted candidates -> 404; unprocessed
  candidates -> exist with meta-minus-ts shape; filtered
  `X-Total-Count` 114,455 -> 96,418 -> 87,483 tracking deletes exactly
  (deleted-delta == filtered-delta).
- Apply resume proof: state.json `apply_done_batches` advancing
  (20 -> 49+), `apply_candidates_sha` re-pinned, zero `failed`.

## spec_coverage

- item: "1. STREAM /v1/export -> NDJSON spool (full backup before delete)"
  status: partial
  note: "export cannot finish job-runs on :11027 (120s write timeout,
  verified x3); script spools exactly the ts-less delete set via
  filtered /v1/search instead — every deleted doc has a backup line.
  Attempt-1 built it; attempt-2 verified + fixed resume."
- item: "2. Parse each doc: meta.ts present -> KEEP; absent -> ts_end from contentMd envelope"
  status: done
  note: "classify() implements; counts verified (0 meta.ts anomalies,
  0 undated/unparseable in the ts-less set)."
- item: "3. ts-less docs with ts_end older than cutoff -> delete candidates {key,lang}"
  status: done
  note: "103,674 candidates at --days 10; 21d default yields 0 because
  residue is only 10-16d old — spec-sanctioned override, documented."
- item: "4. --dry-run default report; --apply delete-batch 500-1000 retry/backoff resumable"
  status: partial
  note: "script complete + tested + committed; --apply IN FLIGHT
  detached on mn01 (~49/208 batches, ETA ~4h, resumable via state.json;
  straggler watcher armed for the never-spooled tail)."
- item: "5. After deletes: POST /v1/compact then re-check stats + DB size"
  status: partial
  note: "/v1/compact does not exist on this mddb fork (404 verified) —
  byte reclaim deferred to offline mddbd -compact-db lane (weekly
  job:mddb-cms-compact picks it up); apply-result.json captures
  before/after stats + filtered totals on completion."
- item: "6. Post before/after stats as card comms; keep export NDJSON until verified"
  status: partial
  note: "before-stats + progress + anomaly comms posted; final
  before/after auto-posts via --card on apply completion (or next
  attempt verifies apply-result.json). NDJSON backup retained on mn01."
- item: "SAFETY: export-first mandatory; per-batch verify; error-streak stop; never touch meta.ts docs"
  status: done
  note: "all enforced in script and verified live (spool verified before
  apply; apply refuses unverified spool; meta.ts docs never candidates;
  failed=0 so far)."

lessons:
- "/v1/stats documentCount/metaIndexCount are TTL-cached ~24h on
  mddb-cms (MDDB_STATS_TTL=86400) — a confirmed delete does NOT move
  them; verify drains via filtered-search X-Total-Count + /get probes."
- "Resumable delete drains must pin time-derived fields (cutoff,
  age_days) into state on first run — a re-classify that drifts them
  changes candidates.jsonl sha and trips resume guards; write only
  deterministic fields ({key,lang,ts_end})."
- "delete-batch notFound is honest (verified: real doc deleted, fake
  key notFound) — high notFound means docs were ALREADY gone (concurrent
  deleter/orphaned server-side commits), not a script bug; filtered
  X-Total-Count reconciles the truth."
- "mddb deleteWhere/delete-batch calls that outlive the 120s write
  timeout keep committing server-side (OPS-1502) — journal WARN
  'response not delivered' on mddb-cms is the signature; orphans show
  up later as unexplained doc-count drops."
- "Offset-paged /v1/search spool over a live-mutating filtered set
  skips docs (shifting offsets) — budget a second-pass straggler spool
  after the drain; keep each pass's NDJSON in a separate backup dir so
  earlier backups (the rollback) are never overwritten."
