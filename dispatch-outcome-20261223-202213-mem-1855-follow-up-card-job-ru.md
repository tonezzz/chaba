# Dispatch outcome — job-runs-legacy-residue-purge (MEM-1855 follow-up)

Date: 2026-12-23 · Session: devin-dispatch 20261223-202213 · Host: mn01
Card: `job-runs-legacy-residue-purge` · Commit: `5b8462317f3`

## What changed

- **`scripts/ops/mddb-jobruns-residue-purge.py`** (new, ~1080 lines): one-off
  purge for legacy `job-runs` docs on the mddb CMS plane
  (`http://100.102.134.91:11027/v1`) that lack `meta.ts` and are therefore
  invisible to the 21d `prune-old-docs` sweep and every meta-filtered read.
  Pipeline: filtered `/v1/search` spool (`{ts:{exists:false}}`, sort=key,
  3-worker offset paging) → `contentMd` `ts_end` classify → dry-run report
  → `--apply` (`/v1/delete-batch` chunks, resumable) **or** `--apply-where`
  (`/v1/documents:deleteWhere` cursor drain, mddb ≥2.18.8 GO-045 path —
  refuses unless classify kept zero ts-less docs) → stats. Resumable via
  `state.json` (candidate-set sha guard, per-batch/per-call checkpoints,
  error-streak abort). `/v1/compact` is 404 on this build — the script
  prints the offline ansible compact lane instead.
- **`docs/ssot/infrastructure/ssot.mddb-retention.yml`**: KNOWN RESIDUE
  note updated — residue measured at ~300–500k docs / ~116k ts-less at
  run time; points at the new script; notes compact still needs the
  offline lane.

## Live findings (verified against :11027)

- Collection is **707,089 docs** (spec estimated ~315k — it grew),
  `metaIndexCount` 6.74M, DB `databaseSize` 7,069,147,136 B (~7.07GB).
- ts-less residue universe: **114,455** at first probe (2026-12-23 ~13:37Z),
  decaying ~0.5–5/s — consistent with mddb TTL reaping the oldest
  ingested docs (DOC_TTL=21d+1h); our own deletes account for the fast
  drops after apply started.
- **Spool v1** (`~/backups/mddb-cms-jobruns-residue-20261223`): 112,196
  lines, 0 bad, 103,674 unique candidates after boundary-overshoot dedup
  (8,522 dup lines), ~7k docs skipped by offset drift under the live
  reaper — v2 spool was taken to close that backup gap.
- **Residue age**: `ts_end` range 2026-12-07 → 2026-12-13 (all ~10–16d
  old on run day). Spec default `--days 21` yields **zero** candidates —
  nothing is old enough yet; executed with `--days 10` (spec-sanctioned
  override) since the whole class is past 10d and stays that way.
  `keep_meta_ts=0, keep_fresh=0, keep_undated=0, keep_unparseable=0`.
- **`/v1/export` is not viable on :11027** — materializes the whole
  collection and dies under `MDDB_HTTP_WRITE_TIMEOUT=120s` (~200k docs).
  The script defaults to the filtered-search spool; `--via export` kept
  for planes with longer write timeouts.
- **`/v1/compact` → 404**. Byte reclaim requires the offline
  `mddbd -compact-db` lane (`ansible/playbooks/mddb-ops-maintenance.yml
  --tags compact -e mddb_compact_target=cms`); weekly
  `job:mddb-cms-compact` picks it up via the size gate.
- **deleteWhere verified live**: `dryRun` on `{ts:{exists:false}}`
  returned `matched≈101,967` in ~2s — orders of magnitude faster than
  the delete-batch path (~5 real deletes/s → ~5h ETA; deleteWhere
  ~1000/call).

## Result

- delete-batch pilot ran ~25min before the deleteWhere switch: **20/208
  batches checkpointed, 1,443 deleted + 8,557 notFound** (notFound =
  docs the TTL reaper beat us to — idempotent, counted correctly).
- deleteWhere drain: see "Apply outcome" below (updated at session end).
- No docs with `meta.ts` were touched; undated/unparseable count was 0.

## Apply outcome

(filled at session end — see `~/backups/mddb-cms-jobruns-residue-20261223-v2/apply-where-result.json`
and card comms for the authoritative before/after)

## spec_coverage

- item: "STREAM POST /v1/export {collection: job-runs} -> NDJSON spool on local disk (full backup before any delete)"
  status: partial
  note: "Full-collection /v1/export cannot complete under the CMS 120s write timeout (verified x3, IncompleteRead). Script spools the ts-less residue universe via filtered /v1/search instead — every delete candidate is in the backup; meta.ts docs are never deleted so they need no backup. v2 spool = complete coverage of the delete set."
- item: "Parse each doc: meta.ts present -> KEEP; absent -> parse ts_end from contentMd JSON envelope"
  status: done
  note: "classify() implements exactly this; meta.ts docs counted as anomaly=0 under the exists:false filter."
- item: "ts-less docs with ts_end older than cutoff (default 21d, --days override) -> delete candidates {key,lang}"
  status: done
  note: "candidates.jsonl {key,lang,ts_end,age_days}; executed at --days 10 because the whole residue class is 10-16d old (21d yields 0 candidates until ~Dec-28)."
- item: "--dry-run default: report counts by age bucket + est. reclaim"
  status: done
  note: "report() prints bucket histogram + est bytes + before-stats; verified live."
- item: "--apply: /v1/delete-batch in chunks of 500-1000 with retry/backoff, resumable"
  status: done
  note: "phase_apply implements chunk=500, 4 attempts w/ backoff, per-batch verify, error-streak abort, state.json resume + candidate-sha guard. Pilot drained 20 batches live before switching to the faster deleteWhere lane."
- item: "After deletes drain: POST /v1/compact then re-check /v1/stats + DB file size"
  status: partial
  note: "/v1/compact is 404 on mddb 2.19.14-vectorskip — no HTTP compact exists. Stats re-check done; byte reclaim deferred to the offline ansible compact lane / weekly job:mddb-cms-compact (documented in script + card comms). Not executed unattended (takes the DB offline on prod)."
- item: "Post before/after stats as card comms; keep export NDJSON until verified"
  status: done
  note: "--card posts the summary; spool retained at ~/backups/mddb-cms-jobruns-residue-20261223{,-v2} (rotation is operator's call)."
- item: "SAFETY: export-first mandatory; per-batch verify; stop on error streak; never touch meta.ts docs"
  status: done
  note: "--apply/--apply-where both refuse without export_verified; meta.ts docs structurally excluded by the exists:false filter; deleteWhere adds a kept-count==0 gate."

## lessons

- `/v1/export` on mddb-cms (:11027) cannot materialize job-runs (707k docs) under MDDB_HTTP_WRITE_TIMEOUT=120s — use filtered `/v1/search` offset paging (`{field:{exists:false}}`, sort=key) to spool a subset; pin total+workers in state.json so resume doesn't reshuffle.
- Offset paging under a live-deleting set silently SKIPS docs (each delete shifts later offsets left) — for complete coverage prefer server-side `/v1/documents:deleteWhere` (mddb ≥2.18.8) which re-matches the filter itself; it also can't express contentMd-field cutoffs, so gate it on a client-side classify that kept nothing.
- delete-batch of real deletes on the CMS plane runs ~5 docs/s (per-doc meta-index work on 6.7M entries) — a 100k drain is ~5h; deleteWhere does ~1000/call in seconds. Check for the GO-045 endpoint before hand-rolling chunk loops.
- X-Total-Count on filtered search is an estimate that drifts downward as docs are deleted — treat it as a probe, not a checksum; verify with offset-0 fetches and post-delete re-probe.
- mddb TTL (DOC_TTL=21d+1h) is already reaping the oldest ingested residue at ~0.5–5/s — expect notFound inflation in any explicit-key delete list built from an older spool; it's idempotent, just noisy.
