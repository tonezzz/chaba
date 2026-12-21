# dispatch outcome — ops-mddb-cms-stats-walk-db-growth-20261221 (attempt 2)

Session: devin-dispatch on idc02, worktree
`dispatch-wt-20261221-210844-goal-reduce-the-recurring-full`, branch
`dispatch/20261221-210844-goal-reduce-the-recurring-full`.
Card: `ops-mddb-cms-stats-walk-db-growth-20261221` (MEM-2940).
Prior attempt: `dispatch/25691221-190437-...` (tony-dell) — its 4 commits
are merged into this branch via merge commit `29d87402dec`.

## Why this attempt existed

Attempt 1 delivered all spec items but merge-sweep could not land it:
`stacks/idc03/mddb-cms/mddb-cms.container` conflicted with origin/master
(vectorskip image bump + comment block landed upstream while the
dispatch held `MDDB_STATS_TTL=86400`). Tony answered the merge-conflict
request: "resolve — let devin resolve the conflict and land it".

## What changed this session

1. **Conflict resolved + prior work landed on this branch.** Merged
   `origin/dispatch/25691221-190437-goal-reduce-the-recurring-full`
   into this worktree's branch; resolved the container conflict keeping
   BOTH sides — `Image=localhost/mddb:2.19.14-vectorskip` + the
   vector-skip comment block (master) AND `MDDB_STATS_TTL=86400`
   (dispatch). Commits now on this branch: `5b29434` (TTL),
   `b74845c`+`8e2f736` (decision record + storage-layout eval),
   `9b07714` (attempt-1 outcome doc), `29d8740` (merge).

2. **Live verification (idc03, 21:13-21:16 ICT).**
   - mddb-cms restarted ~19:50 onto `mddb:2.19.14-vectorskip`
     (container + generated unit both carry it).
   - Journal 19:57:46: `database statistics computed took=5m51s
     nextAfter=24h0m0s` — **the 24h TTL is live and verified**; steady-
     state walks drop ~24/day → ~1/day.
   - `/v1/vector-stats`: job-runs `embedded_documents=0`,
     `total_chunks=0` over 586,770 docs — VECTOR_SKIP fully effective.
   - `/metrics`: `heap_inuse=0.92GiB` (was 2.12GB pre-skip, -57%),
     `sys=3.43GB` — GOMEMLIMIT=1500MiB now has comfortable headroom;
     decision record updated (keep 1500MiB, no change).
   - mddb.db still 65,342,537,728B @21:13 (stable ~2h post-fts-off);
     idc03 load ~4.6/4 cores, writeAdmission refused = 0 in last 30min
     — acute congestion has eased.

3. **Approved remediation filed + queued.** Tony's 20:57 answer
   approved "fts-reindex at next quiet window + off-cycle compact this
   week". Filed `mddb-cms-job-runs-fts-reindex-purge-off-92c07f`
   (MEM-2944, queued) with a self-contained spec: measurable
   quiet-window gate (load5/core <1.0 ×3 samples, /health+/v1/stats
   reachable, no writeAdmission growth, no backup/restart overlap,
   no `mddb-compact.off` kill-switch), preferred ICT windows
   23:00-02:00 / 03:00-04:30, ordered steps
   (`POST /v1/fts-reindex {"collection":"job-runs"}` → wait for
   completion → `ansible-run.sh playbooks/mddb-ops-maintenance.yml
   --limit idc03 --tags compact -e mddb_compact_target=cms
   -e mddb_ops_compact_apply=true`), verification, and a
   defer-via-board-request path so a non-quiet pickup does not burn
   attempts.

4. **Decision record updated**
   (`docs/ssot/jobs/mddb/2026-12-21-mddb-cms-stats-walk-db-growth.yml`):
   post-VECTOR_SKIP heap measurement, live nextAfter=24h verification,
   followups closed out (fork card `mddb-fork-stats-walk-scheduling`
   MEM-2941 already in backlog; execution card id recorded).

## Spec coverage

spec_coverage:
  - item: "1. Decide stats cadence MDDB_STATS_TTL 3600->21600/86400 after checking /v1/stats consumers; apply via quadlet env + daemon-reload + restart in quiet window; verify nextAfter"
    status: done
    note: "Consumer audit + TTL=86400 decision + live quadlet staged by attempt 1; THIS session verified live: generated unit carries --env MDDB_STATS_TTL=86400 and journal 19:57:46 shows nextAfter=24h0m0s after the vectorskip restart. Commit conflict resolved so the repo change can land."
  - item: "2. Review stats scheduling during low-traffic hours (fork scheduling); file mddb-fork card if TTL alone insufficient"
    status: done
    note: "TTL cannot gate the first-demand post-boot walk — card mddb-fork-stats-walk-scheduling (MEM-2941) filed in backlog by attempt 1; verified still present."
  - item: "3. DB growth: document mddb.db size trend, project runway vs idc03 disk, evaluate STORAGE-LAYOUT.md per-collection layout or compaction/retention for job-runs FTS postings; fts-reindex purge scheduled or executed"
    status: partial
    note: "Trend + runway (~4d at worst-case 16GiB/day) + STORAGE-LAYOUT eval documented in the decision record (attempt 1). fts-reindex + off-cycle compact were ESCALATED and Tony approved at 20:57 — this session filed+queued execution card MEM-2944 with quiet-window gate; purge not yet executed (needs the approved ~1h window)."
  - item: "4. GOMEMLIMIT review: 1500MiB vs vector working set — measure post-VECTOR_SKIP before changing"
    status: done
    note: "Measured post-deploy this session: heap_inuse 2.12GB -> 0.92GiB, job-runs vectors fully skipped (0 chunks / 586,770 docs). Decision: keep 1500MiB — recorded in decision record."

## How to verify

- `git log --oneline origin/master..HEAD` on this branch shows the 5
  commits incl. the merge; `stacks/idc03/mddb-cms/mddb-cms.container`
  has `Image=localhost/mddb:2.19.14-vectorskip` AND
  `Environment=MDDB_STATS_TTL=86400`.
- Live: `ssh idc03 'journalctl --user -u mddb-cms.service --since today
  | grep "database statistics"'` → latest line `nextAfter=24h0m0s`.
- `curl -s http://100.102.134.91:11027/v1/vector-stats | jq
  '.collections["job-runs"]'` → embedded_documents 0.
- Card MEM-2944 queued — its dispatch executes reindex+compact in the
  next quiet window.

lessons:
- "Merge-sweep conflicts strand dispatch branches silently — when a card bounces back for 'resolve conflict', merge the old dispatch/* branch into the new worktree branch rather than re-doing the work; check `git ls-remote origin | grep <old-branch>` first."
- "board-api /card POST can hit 'board write lock saturated — retry' under load; just retry after ~5-10s."
- "mddb-cms live state is checkable from any fleet host: ssh idc03 + user journalctl; the generated quadlet under ~/.config/containers/systemd/ shows the ACTUAL running env (repo file may lag live edits)."
- "VECTOR_SKIP verification is two-sided: /v1/vector-stats collection shows embedded_documents=0 AND /metrics heap_inuse drops (~2.1GB->0.9GiB observed) — check both before recording the GOMEMLIMIT decision."
