# dispatch outcome — ops-mddb-cms-stats-walk-db-growth-20261221

Session: devin-dispatch on tony-dell, worktree
`dispatch-wt-25691221-190437-goal-reduce-the-recurring-full`, branch
`dispatch/25691221-190437-goal-reduce-the-recurring-full`.
Card: `ops-mddb-cms-stats-walk-db-growth-20261221` (MEM-2940).
Decision record: `docs/ssot/jobs/mddb/2026-12-21-mddb-cms-stats-walk-db-growth.yml`.

## What changed

1. **Stats cadence decided + staged.** Consumer audit of every
   `/v1/stats` (and shared-walk) consumer on mddb-cms :11027 showed all
   tolerate day-old counts — `databaseSize` and the collection list are
   live reads, only counts/checksums come from the cached walk, and
   collection-set churn triggers `refreshWalk` regardless of TTL
   (mddb-fork `db_stats_live.go` #466). Decision: `MDDB_STATS_TTL`
   3600 → **86400** (24h; ~24 walks/day → ~1/day, each ~6.5min of
   ~300MB/s fuse-overlayfs reads). Applied in
   `stacks/idc03/mddb-cms/mddb-cms.container` (commit `5b29434`) and
   staged live on idc03 (`~/.config/containers/systemd/mddb-cms.container`
   + `daemon-reload`; generated unit verified carrying
   `--env MDDB_STATS_TTL=86400`; backup `.bak-20261221`).
   **Restart deferred — no quiet window**: at 19:24 idc03 load1 was
   18.5 and writeAdmission `refused=1271` climbing (active congestion
   collapse; even the watchdog canary write is 503ing). Any restart —
   weekly `mddb-restart` Sun 05:00, wedge-watchdog auto-restart, or a
   manual quiet-window one — applies the env. Verify post-restart:
   journal `database statistics computed ... nextAfter=24h0m0s`.

2. **Fork scheduling card filed.** TTL cannot gate the first-demand
   post-boot walk, which lands inside the fragile boot window next to
   the vector rebuild — filed `mddb-fork-stats-walk-scheduling`
   (MEM-2941): `MDDB_STATS_WARMUP_S` suppression + optional
   `MDDB_STATS_WINDOW` low-traffic gate.

3. **DB growth runway documented.** mddb-cms `mddb.db` (bbolt, never
   shrinks): 12.62GiB live (11-24) → 78.6GB file compacted to 10.3GB
   (12-18, Tony-approved) → **60.9GiB on 12-21 19:12**, i.e. ~16GiB/day
   regrowth. This morning's scheduled `mddb-cms-compact` (Mon 07:00)
   SKIPPED on `/v1/stats` unreachable during the wedge. Disk: 290G,
   227G used, **63G free (79%) → ~4 days to ENOSPC (~12-24/25), before
   the next scheduled compact (Mon 12-28)**. Evaluated
   `docs/STORAGE-LAYOUT.md` per-collection layout — right long-term
   shape (job-runs churn isolated per-file) but an offline migration,
   not for under disk pressure. FTS-reindex mechanism verified:
   `POST /v1/fts-reindex {"collection":"job-runs"}` → `status:"removed"`,
   `FTSIndex.RemoveDocs` over all IDs (postings → freelist; file bytes
   reclaimed only by compact). NOT executed — host saturated; escalated
   via board request `idc03-disk-runway-is-4-days-...` with options
   (recommended: fts-reindex at next quiet window + off-cycle compact
   this week).

4. **GOMEMLIMIT decision recorded.** Live `/metrics`:
   `heap_inuse=2.12GB` vs `GOMEMLIMIT=1500MiB` — ~35% over the soft
   limit, GOGC=150 absorbing it. Job-runs float32 vectors
   (~354k×1024d×4B ≈ 1.45GB) are the dominant heap resident and have
   zero vector-search consumers. **Decision: keep 1500MiB — do not
   raise** (raising feeds dead-weight vectors); VECTOR_SKIP
   (mddb-fork-vector-skip-embed-skip-collections, in flight on con01)
   removes ~1.4GB at load; re-measure `heap_inuse` after that deploy.

## Result

- Repo: 3 commits on the dispatch branch (quadlet env, job doc ×2).
- Live idc03: quadlet env staged + daemon-reload verified; no restart
  performed (host in active congestion collapse — restarting would
  have been irresponsible); fts-reindex not run (same reason).
- Board: progress comms posted; request raised for fts-reindex +
  compact timing; fork card MEM-2941 filed.

## How to verify

- `git log` on the dispatch branch: `5b29434` (env), `b74845c`,
  `8e2f736` (docs).
- idc03: `grep MDDB_STATS_TTL ~/.config/containers/systemd/mddb-cms.container`
  → 86400; `systemctl --user cat mddb-cms.service | grep STATS_TTL`.
- Post-next-restart: `journalctl --user -u mddb-cms.service | grep
  "statistics computed"` → `nextAfter=24h0m0s`, ~1 walk/day.
- Disk runway: `df -h /` on idc03 + `ls -la .../mddb-cms/data/mddb.db`.

spec_coverage:
  - item: "Decide stats cadence MDDB_STATS_TTL 3600->21600/86400 + consumer check"
    status: done
    note: "consumer audit documented in job doc; chose 86400; committed + staged live"
  - item: "Apply via quadlet env change + daemon-reload + restart in quiet window; verify nextAfter"
    status: partial
    note: "env change + daemon-reload applied and verified in generated unit; restart deferred (no quiet window — active congestion collapse); nextAfter verification pending next restart"
  - item: "Review low-traffic-hours stats scheduling; file mddb-fork card if TTL insufficient"
    status: done
    note: "TTL insufficient for post-boot first-demand walk; filed mddb-fork-stats-walk-scheduling (MEM-2941)"
  - item: "DB growth: size trend + runway vs idc03 disk + STORAGE-LAYOUT/compaction evaluation"
    status: done
    note: "trend + ~4d runway documented; STORAGE-LAYOUT.md evaluated; scheduled-compact gap found (Mon run skipped during wedge)"
  - item: "fts-reindex purge scheduled or executed"
    status: partial
    note: "mechanism verified (POST /v1/fts-reindex -> status:removed); not executed — host saturated; timing escalated via board request"
  - item: "GOMEMLIMIT review: measure post-VECTOR_SKIP before changing"
    status: done
    note: "VECTOR_SKIP not yet deployed (fork WIP on con01); measured current heap 2.12GB vs 1500MiB; decision recorded: keep limit, re-measure post-VECTOR_SKIP"

lessons:
  - "mddb stats walks are demand-driven, not timer-driven: the wedge-watchdog's 2-min /v1/vector-stats polls keep demand alive 24/7, so TTL is the only cadence lever — and it never gates the first post-boot walk."
  - "cachedWalk serves collection NAMES live every call (db_stats_live.go #466) and databaseSize is live file size — /v1/stats TTL only ages counts/checksums, so big TTL bumps are safe for diagnostic consumers."
  - "bbolt file regrowth can be enormous post-compact: mddb-cms went 10.3GB->60.9GiB in ~80h (~16GiB/day) — scheduled weekly compact cannot keep pace; disk runway must be projected in days, not weeks."
  - "The weekly mddb-cms-compact health-gates on /v1/stats — during a wedge it SKIPs silently-ish (result JSON status=skipped); check reports/mddb-compact/ before assuming the cadence ran."
  - "GOMEMLIMIT is a soft heap limit, not RSS: heap_inuse can sit ~35% over it with GOGC=150 absorbing — judge by go_memstats_heap_inuse on /metrics, and remember mmap'd bbolt pages never count as heap."
