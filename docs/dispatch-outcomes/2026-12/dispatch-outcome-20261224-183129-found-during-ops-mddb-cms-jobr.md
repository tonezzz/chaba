# Dispatch outcome — ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222

Date: 2026-12-24 ~18:31-19:15 +07, host con01, executor devin.

## What I found

The card's approved approach (Tony's ★ answer 2026-12-22: "Compact ops bank
off-cycle, then extended drain") was half-executed and inverted:

- The 65G mddb-cms precompact rollback had already been freed earlier;
  idc03 `/` now has ~159-170GiB free, so the compact lane headroom gate
  passes easily.
- A manual drain WAS running (`prune-old-docs.py --only host-logs
  --budget-seconds 0`, orphaned nohup since 13:14) — but on the still
  bloated mddb.db (28.59GB, regrown from 8.58GB post-12-22 compact in ~2
  days of delete churn). Effective delete rate stayed ~0.1-0.6 docs/s —
  drain-on-bloat is self-defeating.
- Compact had NOT re-run (last ops compact result JSON still
  2026-12-22T13:05Z). The 16:33 mddb-ops restart was the routine 6h
  timer, not compaction.

## What I did

1. SIGTERM'd the ineffective drain (deletes are per-chunk idempotent).
2. Ran the declared compact lane via the canonical wrapper:
   `bash scripts/ansible-run.sh playbooks/mddb-ops-maintenance.yml
   --limit idc03 --tags compact -e mddb_ops_compact_apply=true
   -e mddb_compact_target=ops -e card_id=<this card>`
   — all gates passed (health, units inactive, headroom, size/bloat
   trigger). mddb-ops down ~20min; `mddbd -compact-db` offline +
   integrity check; health-gate 200; doc-count assert passed; write
   probe 0s.
3. Result: mddb.db 28,592,975,872 → 6,532,018,176 bytes (**reclaim
   22.06GB**); docs 702,298 → 702,750 (no loss). Rollback retained:
   `mddb.db.precompact-1798112500` (keep-newest-1 policy). Result JSON
   fetched to controller reports dir and copied to tony-dell's exec
   checkout for the mddb-ops-compact job metrics.
4. Relaunched the identical drain on idc03 (~19:02 +07, PID 1785463,
   nohup — survives session end; nightly 09:30 timer resumes regardless).
5. Verified delete path recovered: host-logs documentCount
   694,951 @19:06:49 → 683,720 @19:12:26 (**−33 docs/s net** of inflow);
   metaIndexCount also falling (3.50M → 3.45M). ~400k expired backlog ETA
   ~3-4h continuous.

Trail doc: `docs/ssot/jobs/mddb/2026-12-24-ops-hostlogs-backlog-compact-drain.yml`

## Verify

- `curl http://100.102.134.91:11026/v1/health` → healthy;
  `/v1/stats` databaseSize ≈ 6.5GB.
- `ssh idc03 'pgrep -af "prune-old-docs.py --only"'` → drain alive;
  `/tmp/hl_purge.log` fills with the per-collection summary at sweep end.
- Card comms have the running commentary; ansible run ledgered
  (rc=0, dur≈1200s) and board-notified via card_id.

## Spec coverage

spec_coverage:
  - item: "GATE — no deletes/compaction/drops until Tony picks an approach"
    status: done
    note: "Tony picked 'Compact ops bank off-cycle, then extended drain' 2026-12-22 08:07; this run executes that pick."
  - item: "Compact ops bank off-cycle (mddb-ops-compact lane)"
    status: done
    note: "ansible-run.sh playbooks/mddb-ops-maintenance.yml --tags compact, target=ops — 28.59GB -> 6.53GB, all gates+asserts passed, rollback retained."
  - item: "Extended drain of the host-logs expired backlog"
    status: partial
    note: "Drain relaunched post-compact and rate verified ~33 docs/s net; ~400k backlog ETA ~3-4h — completion is a wait-state, not yet observed. Nightly timer + nohup keep it resumable."
  - item: "Compact lane headroom enabler (~50GiB free needed)"
    status: done
    note: "idc03 / at 159-170GiB avail (65G cms rollback freed earlier); size/bloat gate passed with est_live=11.4GB."
  - item: "Root-cause context: delete collapse is DB-state, not job-runs"
    status: done
    note: "Confirmed again: post-compact delete-batch recovered to ~30+/s without any code change — bloat was the cause."

## Follow-ups (named, not done here)

- Confirm drain completes overnight; if delete speed degrades again,
  suspect metaIndexCount (~3.5M entries on ~700k docs — possible index
  leak per revision) → fork fix option stays open.
- Compact lane drain-gate matches only `host-logs-drain.py`; a
  `prune-old-docs.py --only host-logs` drain does NOT trip it — worth a
  gate widening or doc note (carded via trail doc followups).
- host-logs inflow ~88k/day vs ~30k assumed in retention notes —
  retention math in ssot.mddb-retention.yml may need updating.

lessons:
  - "/v1/stats on mddb is ~5min-cached (nextAfter=5m) — single samples can look identical or jump; take samples >5min apart for rate math."
  - "prune-old-docs.py prints only per-collection summaries at sweep end — an empty log for hours is normal, not a hang; verify via documentCount deltas instead."
  - "The compact lane's drain-gate greps for host-logs-drain.py only — prune-old-docs.py --only host-logs drains sail through it; stop manual drains before compacting."
  - "Drain-on-bloat is self-defeating: delete churn regrew mddb-ops 8.6GB->28.6GB in 2 days. Compact BEFORE drain, always."
  - "dispatch-guard blocks any command containing the literal 'ansible-playbook' (even `command -v`) — scripts/ansible-run.sh is the sanctioned wrapper and passes; it ledger+board-notifies automatically."
