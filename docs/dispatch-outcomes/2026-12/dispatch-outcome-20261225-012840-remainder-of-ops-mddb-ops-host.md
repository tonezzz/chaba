# Dispatch outcome — ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-238a7a

Date: 2026-12-25 ~01:28-02:05 +07, host con01, executor devin.
Spec-gap remainder of ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222;
single uncovered item: "Extended drain of the host-logs expired backlog".

## What I found

The extended drain approved by Tony (★ 2026-12-22: compact off-cycle,
then extended drain) is STILL RUNNING but no longer on the trajectory
the last verify projected:

- Drain alive: `prune-old-docs.py --only host-logs --budget-seconds 0`,
  PID 1785463 on idc03, ~6h45m elapsed (nohup since 2026-12-24 ~19:02
  +07), one ESTABLISHED conn to mddb-ops :11026, `/tmp/hl_purge.log`
  empty = normal mid-sweep (script prints only at end).
- Survived the routine mddb-ops-daily-restart at 22:32 +07 (per-call
  connections; only the in-flight chunk is lost, deletes idempotent).
- **Rate degraded ~10x**: net ~11 docs/s at 19:12-21:16 → ~4 docs/s
  21:19-01:33 → ~1.3-2 docs/s in the last hour. delete-batch calls now
  take ~90-150s per 500-doc chunk (conn churn measured); a 10-key
  probe batch returns in ~0.6s, so the cost is real per-doc
  commit+meta-index work (~0.25s/doc server-side), not fixed overhead.
- Backlog: expired **250,225 / 529,736** @~01:57 (dry-run, read-only) —
  down from 402,691 @15:10 yesterday but far from done.
- Revised ETA: **~17-35h** at current rate → late 2026-12-25 / 26,
  NOT the ~05:00-06:00 +07 estimate posted at 21:19.
- Re-bloat race is back: mddb.db 6.53GB → **9.87GB** in ~6.75h
  (~0.5GB/h delete churn); at this rate it approaches the ~20-30GB
  collapse zone right around when the drain would finish.
- Server healthy otherwise: mddb-ops up since 22:32 restart,
  restarts=0, cpu ~84%, mem ~223MB/2G cap; host load ~10 on 4 cores;
  idc03 / 145G free.

## What I did

- Verified drain liveness, per-call cadence, and backlog via three
  dry-run counts (~25-30min apart), /v1/stats fresh samples, conn-churn
  sampling, and a 10-key delete-batch latency probe (notFound, ~0.6s).
- Confirmed nightly `prune-old-docs.timer` fires 09:32 +07 today
  (`--budget-seconds 0`, 3h cap) — it will overlap the nohup drain if
  still running; idempotent but doubles load.
- Wrote trail doc with a decision tree for the next reader:
  `docs/ssot/jobs/mddb/2026-12-25-ops-hostlogs-drain-rate-degraded-verify.yml`
- Posted progress + findings comms to the card.
- No deletes, compaction, or config changes — read-only verify
  (approved plan already in flight; gate respected).

## Verify

- `ssh idc03 'pgrep -af "prune-old-docs.py --only"'` → PID 1785463.
- `curl http://100.102.134.91:11026/v1/stats` → host-logs
  documentCount≈531k falling ~1-4/s; metaIndexCount 2.68M.
- `ssh idc03 'cd ~/CascadeProjects/chaba && python3 scripts/ada/
  prune-old-docs.py --dry-run --only host-logs'` → expired count;
  safe to run alongside the drain.
- `/tmp/hl_purge.log` on idc03 fills with the per-collection summary
  when the sweep exits — that is the completion signal.

## Spec coverage

spec_coverage:
  - item: "Extended drain of the host-logs expired backlog"
    status: partial
    note: "Drain is running and net-deleting (~250k expired remain @01:57, ~1-4 docs/s, ETA ~17-35h) — completion is still a wait-state; rate degraded ~10x since yesterday evening and mddb.db regrowth (~0.5GB/h) re-opens the collapse race. Trail doc carries the decision tree for pause/compact/relaunch."

## Follow-ups (named, not done here)

- If drain finishes with residue (docs expired after its 19:01 export
  snapshot, est. ~30-60k), the 09:32 timer or a relaunch clears it.
- Post-drain: compact lane run (DB will hold ~12-18GB churn-bloat),
  then free `mddb.db.precompact-1798112500` (28.6GB) after soak.
- If mddb.db approaches ~15-20GB with >100k expired queued: stop drain
  → compact lane → relaunch (do NOT compact under a live drain — the
  drain-gate fix in ansible/playbooks/mddb-ops-maintenance.yml covers
  prune-old-docs.py; confirm it is live on idc03's checkout first).
- metaIndexCount ~5x doc count survives compaction — the fork/script
  fix option (parent request option 4) remains the root-cause lever if
  per-doc delete cost stays ~0.25s.

lessons:
  - "Delete-drain rate is NOT stable across a multi-hour run: ~11 docs/s -> ~1-4 docs/s within 6h on the same compacted DB — always re-measure with dry-run deltas before quoting an ETA; the 21:19 'done by 06:00' estimate was stale by morning."
  - "A 10-key /v1/delete-batch probe returns in <1s — fixed per-call cost is trivial; slow calls (~120s/500 docs) are pure per-doc commit+meta-index work, so shrinking BULK_DELETE_CHUNK cannot speed the drain."
  - "mddb-ops-daily-restart (6h, OPS-3039) does NOT kill a prune-old-docs drain — urllib opens a fresh conn per call; only the in-flight chunk retries. Don't panic at a restart timestamp mid-drain."
  - "prune-old-docs.py --dry-run --only host-logs is safe to run WHILE the real drain runs (read-only export) — the cheap progress probe; just don't run a second real drain."
  - "Delete churn regrows mddb-ops ~0.5GB/h even post-compact — a multi-day drain races DB re-bloat; the compact-then-drain ordering may need to become drain-pause->compact->drain-resume if the DB re-enters the collapse zone mid-drain."
