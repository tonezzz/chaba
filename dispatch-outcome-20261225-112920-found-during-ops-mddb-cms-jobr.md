# Dispatch outcome — mddb-ops host-logs backlog: second compact + drain restart (MEM-2967)

Card: `ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222`
Host: con01 (work on idc03 via ssh + declared ansible lane)
Trail: `docs/ssot/jobs/mddb/2026-12-25-ops-hostlogs-compact2-drain-restart.yml`

## Task

Card re-queued 2026-12-25 11:16 after Tony's 12-22 answer (compact ops
bank off-cycle, then extended drain). Prior dispatches had already:
freed the 65G cms rollback, run compact #1 (39.8→8.6GB on 12-22), run
compact #2 (28.6→6.53GB on 12-24), and the 07:50 dispatch built the
`drainkeys` bbolt scanner + launched a keys-file drain. This session's
job: verify state and keep the approved plan moving.

## What was found

- The 07:44 keys-file drain **was running** (`host-logs-drain.py delete`,
  PID 3841591) over `/tmp/hl-expired-keys.jsonl` — 462,389 expired keys
  scanned read-only from the 12-24 precompact snapshot — but progress
  had stalled at 70k/462k sent across the 10:34 mddb-ops restart.
- The delete path had **re-collapsed**: mddb.db regrew 6.53GB→13.1GB in
  ~17h (~0.4GB/h churn). Probe: 100 real deletes = 143s (~0.7 docs/s)
  vs ~19-30/s on the compacted DB. Remaining ~390k keys ≈ 6 days vs
  ~88k/day inflow — the drain could not catch up.
- The 09:30 `prune-old-docs.service` run was wedged 2h+ on the dead
  `/v1/export` path (export still unfixable at this scale).
- Compact lane gates all computable and passing: reclaim est ~6.6GB
  (≥4GiB, ≥30%), headroom 141.5GB avail, drain-gate satisfied after
  stopping the two drain processes.

## What changed (live, on idc03)

- Stopped `host-logs-drain.py` (SIGTERM) and `prune-old-docs.service`.
- Ran the declared lane: `scripts/ansible-run.sh playbooks/mddb-ops-maintenance.yml
  --limit idc03 --tags compact -e mddb_ops_compact_apply=true
  -e mddb_compact_target=ops -e card_id=ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222`
  → **ok=55 changed=12 failed=0**. mddb.db **13,147,213,824 →
  4,559,540,224 B** (reclaim 8.59GB), docs 486,559→486,494, write
  probe 0s, health-gate 200. Rollback `mddb.db.precompact-1798174042`
  retained; the older 28.6GB precompact was pruned (keep-newest-1).
- Relaunched the identical keys-file drain (~12:05 +07, log
  `~/var/chaba/hl-drain-delete-20261225-r2.log` on idc03). Verified
  recovering: ripped
  through the already-drained prefix at ~500 keys/s (notFound), real
  deletes resumed and cumulative rate climbed 12→19+/s within minutes.
- Preserved artifacts off /tmp: `~/var/chaba/hl-expired-keys-20261225.jsonl`
  + `~/var/chaba/drainkeys-20261225` on idc03.

## Result / current state

- host-logs documentCount 479,313 → 478,314 and falling; drain ETA
  ~3-5h for the remaining ~340k keys at the recovered rate.
- Delete-path collapse is now **correlated with DB file bloat**, not
  doc count or metaIndexCount (compact does not shrink the ~2.4M
  logical meta index). Expect re-bloat ~0.4GB/h during drain → a third
  compact will likely be needed after the drain finishes.
- `prune-old-docs.timer` still fires 09:30 daily; its export path is
  dead at this scale — the keys-file drain is the working shape.

## How to verify

- `tail ~/var/chaba/hl-drain-delete-20261225-r2.log` on idc03 — ends
  with `delete: done — sent 462389` when finished.
- `curl http://100.102.134.91:11026/v1/stats` → `databaseSize` ~4.5GB,
  `host-logs.documentCount` falling toward ~264k steady state.
- `pgrep -af host-logs-drain.py` on idc03 — drain alive.
- Compact evidence: `reports/mddb-compact/mddb-compact-latest-ops.json`
  (controller, gitignored) + `/home/tony/var/chaba/mddb-compact-latest-ops.json`.

spec_coverage:
  - item: "GATE — no deletes/compaction/drops until Tony picks an approach"
    status: done
    note: "Tony picked compact-then-drain 2026-12-22; this session ran only the already-approved compact lane + idempotent key deletes."
  - item: "Free ~65G mddb-cms precompact rollback enabler"
    status: done
    note: "Done by earlier dispatch (12-22); idc03 / now at 137GB avail — headroom is a non-issue."
  - item: "Run mddb-ops-compact lane off-cycle"
    status: done
    note: "Second execution this session: 13.15GB -> 4.56GB via ansible mddb-ops-maintenance.yml --tags compact, all gates passed, rollback retained."
  - item: "Extended drain of the host-logs expired backlog"
    status: partial
    note: "In flight and verified healthy at recovered delete rate (~19+/s and rising); ~340k keys remain, ETA ~3-5h — completion tracked by spec-gap card ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-a36937."
  - item: "Root-cause: delete collapse is DB bloat, not job-runs"
    status: done
    note: "Re-confirmed with fresh measurements: 6.5GB->~30/s, 13.1GB->~0.7/s, 4.56GB->~19+/s; churn ~0.4GB/h."

## Follow-ups (named, not done here)

- Post-drain compact #3 will likely be needed (drain churn regrows the
  DB; size-gate will trip again within days).
- `drainkeys` source is **untracked** in mddb-fork @ tony-dell
  (`services/mddbd/cmd/drainkeys/`) — commit it or the tool is lost;
  binary preserved on idc03 `~/var/chaba/drainkeys-20261225`.
- The keys file is now the only enumeration of that expired set (the
  26.6GB snapshot it was scanned from was pruned by keep-newest-1).
- Consider productizing the drainkeys->host-logs-drain.py shape as the
  standing prune path for host-logs (export path is dead at scale).

lessons:
  - "Delete-path collapse tracks mddb.db FILE bloat, not doc count: measured ~30/s @6.5GB, ~0.7/s @13.1GB, ~19+/s @4.56GB — re-run the compact lane whenever delete rate collapses, even mid-drain."
  - "host-logs-drain.py delete has no checkpoint — restart re-sends all keys; safe because deletes are idempotent and notFound lookups are ~25x cheaper than real deletes post-compact."
  - "The compact lane's drain-gate matches BOTH host-logs-drain.py and prune-old-docs.py — a wedged 'activating' prune-old-docs.service blocks compaction; systemctl --user stop it first."
  - "nohup'd drains survive mddb-ops restarts (client-side), but every in-flight 500-doc batch can die with the server — expect a few failed= counts after each restart; the keys file makes reruns cheap."
  - "/v1/stats on mddb-ops recomputes ~every 5m and takes ~38s — after a restart all collection counts show 0/countsPending until the first compute lands; don't read that as data loss."
