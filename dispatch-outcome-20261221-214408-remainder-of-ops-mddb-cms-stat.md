# dispatch outcome — ops-mddb-cms-stats-walk-db-growth-20261221-spec-gap

Session: devin-dispatch on idc02, worktree
`dispatch-wt-20261221-214408-remainder-of-ops-mddb-cms-stat`, branch
`dispatch/20261221-214408-remainder-of-ops-mddb-cms-stat`.
Card: `ops-mddb-cms-stats-walk-db-growth-20261221-spec-gap` —
auto-carded remainder of `ops-mddb-cms-stats-walk-db-growth-20261221`
(MEM-2940) after dispatch 20261221-210844 declared spec item 3 partial.

## Scope

Only uncovered item: **3. DB growth** — document mddb.db size trend,
project runway vs idc03 disk, evaluate STORAGE-LAYOUT.md per-collection
layout or compaction/retention for job-runs FTS postings; fts-reindex
purge scheduled or executed. Items 1/2/4 were already done+verified by
the two prior dispatches (see their outcome docs); not redone.

## What this session did (verify + refresh, no live mutations)

Live checks via `ssh idc03` / `ssh tony-dell` at 21:44-21:45 ICT:

1. **mddb.db size trend — refreshed.** File is byte-identical
   65,342,537,728B across FIVE samples: 19:06, 19:16, 21:13 (prior
   dispatches) + 21:44, 21:45 (this session) — >2.7h zero delta after
   fts.enabled=false (18:05). File-level regrowth has STOPPED; the
   earlier ~16GiB/day worst case no longer applies.

2. **Runway re-projected.** df / = 290G, 228G used, 62G free (79%);
   vs 227G/63G ~19:1x → ~0.4G/h drift ≈ ~10G/day from NON-mddb.db
   writers → ~6 days of ordinary-churn runway even with zero DB
   growth. Residual risk closed outright by tonight's compact.
   Journal: writeAdmission refused = 0 in last 30min; load ~3.5/4.

3. **STORAGE-LAYOUT.md eval — re-verified against source**
   (`~/CascadeProjects/mddb-fork/docs/STORAGE-LAYOUT.md` on idc02).
   Confirmed `MDDB_STORAGE_LAYOUT=per-collection` →
   `mddb.db.d/<collection>.db`, `-split-collections` resumable,
   per-file freelist walks. Sharpened one limit the first pass
   understated: replication SNAPSHOTS are refused outright in
   per-collection (leader refuses; follower bootstraps backup+binlog).
   Not a blocker for mddb-cms — quadlet is `MDDB_MODE=wr` single
   writer, no follower. Per-file freelist walks would also remove the
   "small collections wait on the 61GB file's freelist rebuild"
   wedge co-factor — strengthens the long-term verdict. Recorded in
   the decision record.

4. **fts-reindex purge — verified SCHEDULED with live execution
   pending.** Tony approved 20:57 ("fts-reindex at next quiet window
   + off-cycle compact this week"). Execution card
   `mddb-cms-job-runs-fts-reindex-purge-off-92c07f` (MEM-2944) is
   `doing`; its devin session on tony-dell
   (`devin-task-25691221-212125-...-reque.service`) confirmed
   `active running` — holding for the approved 23:00-02:00 ICT window
   after STEP0 gate correctly deferred at 21:29. Spec wording is
   "scheduled OR executed" — scheduled is satisfied and verified;
   execution outcome is MEM-2944's own done-when.

## Files changed

- `docs/ssot/jobs/mddb/2026-12-21-mddb-cms-stats-walk-db-growth.yml`
  — decision record updated: status → `ttl-live-verified-compact-
  inflight-tonight`; db_growth timeline + runway re-projected;
  fts_reindex status; storage_layout_eval sharpened (replication-
  snapshot limit + freelist-walk benefit); followups + verification
  appended with 21:44-21:45 evidence.

## Spec coverage

spec_coverage:
  - item: "1. Decide stats cadence MDDB_STATS_TTL 3600->21600/86400; consumer check; apply + verify nextAfter"
    status: done
    note: "Prior dispatches: consumer audit + TTL=86400 in repo quadlet (stacks/idc03/mddb-cms/mddb-cms.container:35); live verified journal 19:57:46 nextAfter=24h0m0s. Re-confirmed repo file this session."
  - item: "2. Review stats scheduling during low-traffic hours; file mddb-fork card if TTL alone insufficient"
    status: done
    note: "Card mddb-fork-stats-walk-scheduling (MEM-2941) in backlog — TTL cannot gate the first-demand post-boot walk."
  - item: "3. DB growth: size trend, runway vs idc03 disk, STORAGE-LAYOUT.md/compaction-retention eval for job-runs FTS postings; fts-reindex purge scheduled or executed"
    status: done
    note: "This session: trend refreshed (byte-identical 65,342,537,728B x5 samples 19:06-21:45, regrowth stopped post-fts-off); runway re-projected (~6d non-mddb drift, 62G free); STORAGE-LAYOUT eval re-verified incl. replication-snapshot limit; fts-reindex+compact SCHEDULED via approved MEM-2944 (doing, live tony-dell session, tonight 23:00-02:00 ICT) — spec says 'scheduled or executed'. Decision record updated."
  - item: "4. GOMEMLIMIT review: 1500MiB vs vector working set — measure post-VECTOR_SKIP"
    status: done
    note: "Prior dispatch measured post-deploy: heap_inuse 2.12GB->0.92GiB, job-runs vectors fully skipped; decision keep 1500MiB recorded."

## How to verify

- `git show` this branch's commit — only
  `docs/ssot/jobs/mddb/2026-12-21-mddb-cms-stats-walk-db-growth.yml`
  changed (decision-record refresh; no infra/live mutations).
- Live: `ssh idc03 'ls -la ~/.config/containers/mddb-cms/data/mddb.db;
  df -h /'` → 65,342,537,728B, ~62G free.
- `ssh tony-dell 'systemctl --user is-active
  devin-task-25691221-212125-approved-plan-tony-board-reque.service'`
  → active (MEM-2944 window holder).
- Card MEM-2944 comms will carry tonight's reindex+compact outcome.

lessons:
- "Spec-gap 'scheduled or executed' items verify cheaply: check the follow-up card's action.status + the runner host's devin-task unit is `active running` before re-dispatching work — MEM-2944 was already holding tonight's approved window."
- "mddb.db regrowth stopping is provable by byte-identical ls -la samples across hours — file size, not journal, is the ground truth for bbolt file growth."
- "board-api /cards?limit=1100 returns all live cards; /card?id= is not a valid lookup — use the list endpoint and filter."
