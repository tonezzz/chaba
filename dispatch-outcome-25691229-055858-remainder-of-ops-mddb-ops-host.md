# Dispatch outcome — ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-a36937

Date: 2026-12-29 ~05:59-06:1x +07, host tony-dell, executor devin.
Gen=2 spec-gap remainder of ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222;
single uncovered item: "Extended drain of the host-logs expired backlog".

## What I found

The extended drain approved by Tony (★ 2026-12-22: compact off-cycle,
then extended drain) has already run to completion across the weekend
dispatches — this session verified the end state live on idc03:

- **Backlog is DRAINED.** Authoritative probe: `POST
  /v1/documents:deleteWhere` on mddb-ops :11026 with
  `{collection:host-logs, filter:{ts:{lt:now-3d}}, limit:1,
  dryRun:true}` returned `matched=55,179` at ~06:02 +07 — roughly one
  day of host-logs inflow (~60-90k/day), i.e. normal pre-sweep residue
  for the 09:32 nightly `prune-old-docs` run, not backlog. Compare the
  arc: 626,826 expired on 12-22 → 250,225 on 12-25 ~02:00 → 184,620 in
  the 12-27 06:30 precompact snapshot → 55,179 now.
- **The 12-25 keys-file drain COMPLETED**: `host-logs-drain.py delete`
  over `hl-expired-keys-20261025.jsonl` (462,389 keys) finished
  12-25 ~17:22 +07 — sent 462,389, deleted 187,387, notFound 275,002,
  failed 0 (`~/var/chaba/hl-drain-delete-20261225-r2.log` on idc03).
- **The 12-28 residue-verify drain is still running** (PID 2301415,
  started 12-28 16:12 +07) over 184,620 keys scanned by drainkeys from
  the 12-27 06:30 precompact snapshot: ~100k/184k sent at 13h50m,
  deleted=30, notFound=85,970+ — confirming the expired set was already
  removed before it started; the unsent tail is the same stale keys.
  Left running: idempotent, all-notFound, self-terminates overnight.
- **Caveats owned elsewhere**: mddb.db re-bloated to 28.5GB (delete
  churn ~0.4-0.5GB/h post-compact) — regrowth is card
  `mddb-ops-db-regrowth-delete-churn-bloat-20261225` (MEM-3288; Tony
  picked daily/size-triggered compact cadence 12-25, awaiting_action).
  The 12-28 nightly sweep hit the 3h cap stuck in the dead-at-scale
  /v1/export bulk path; today's 55k residue is that job's work, not
  backlog.

## What I did

- Read the card chain (root archived card comms, gen=1 outcome doc
  `dispatch-outcome-20261225-012840-*.md`, trail docs under
  `docs/ssot/jobs/mddb/`).
- Verified live on idc03: drain process/log state, completed r2 drain
  log, `/v1/stats` (cached — see lessons), precompact snapshot
  inventory, prune-old-docs timer/journal.
- Ran ONE read-only probe: `documents:deleteWhere` with `dryRun:true`
  → `matched=55,179` expired. No deletes, compacts, or drops — the
  spec's GATE respected; the drain was left exactly as found.
- Posted progress + this outcome to the card; wrote trail doc
  `docs/ssot/jobs/mddb/2026-12-29-ops-hostlogs-drain-final-verify.yml`.

## Verify

- `ssh idc03 'curl -s -X POST http://100.102.134.91:11026/v1/documents:deleteWhere -H "content-type: application/json" -d "{\"collection\":\"host-logs\",\"filter\":{\"ts\":{\"lt\":\"<now-3d ISO>\"}},\"limit\":1,\"dryRun\":true}"'` → `matched` should stay O(daily inflow, <~100k) and drop after each successful 09:32 sweep.
- `ssh idc03 'tail ~/var/chaba/hl-drain-delete-20261228.log'` → residue drain finishes `sent 184620` (all notFound tail).
- `ssh idc03 'systemctl --user show prune-old-docs.service -p Result,ExecMainStartTimestamp'` → next run 2026-12-29 09:32 +07.

## Spec coverage

spec_coverage:
  - item: "Extended drain of the host-logs expired backlog"
    status: done
    note: "Verified live 2026-12-29 ~06:02 +07: expired(>3d)=55,179 via deleteWhere dryRun — ~1 day inflow residue for the nightly sweep, vs 626k backlog on 12-22. Weekend keys-file drains deleted 187,387+ docs (r2 drain completed 12-25); 12-28 residue drain confirms stale-keys-only tail. Ongoing daily-expiry flow + DB regrowth are owned by prune-old-docs.timer / MEM-3288 respectively, not this item."

lessons:
  - "`POST /v1/documents:deleteWhere` with `dryRun:true` + `limit:1` returns `matched`=total expired count in ONE call — the cheap authoritative expired-count probe at any DB size; use it instead of export-based `prune-old-docs.py --dry-run` once the collection outgrows /v1/export."
  - "A drainkeys keys-file built from a precompact snapshot goes stale-fast: docs deleted between snapshot and drain-send return notFound — the 12-28 drain's deleted=30/100k proved the backlog was already gone before it started. Scan the NEWEST snapshot (or live DB while stopped) right before relaunching."
  - "mddb `/v1/stats` is cached (statsComputedAt/statsAgeSeconds fields) — documentCount can be ~11h stale; never quote it as live state, use deleteWhere matched or fresh probes."
  - "Delete-drain completion signal is the log tail `delete: done — sent N, deleted D, notFound F` — the 12-25 r2 drain's 19,078s runtime (~5.3h for 462k keys post-compact) is the reference ETA shape."
