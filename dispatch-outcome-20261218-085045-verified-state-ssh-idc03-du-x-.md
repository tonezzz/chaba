# Dispatch outcome — idc03-disk-full-mddb-growth (2026-12-18, tony-omen)

## What I found (verified live on idc03)

- **Immediate crisis already mitigated** by a parallel devin session ~08:40
  (deleted 2 stale `mddb.db.precompact-*` + ~85 leaked `/tmp/merge-sweep-*`
  dirs + takeout/opencode junk ≈ 52G). Card moved to review at 08:59.
- **mddb-ops was DOWN ~5h** — a failure mode nobody had carded: the 04:30
  `mddb-ops-daily-restart` ran `systemctl restart` inside the disk-full
  window; podman couldn't start the container (status=125) and the unit
  stayed `failed` with no retry. `:11026` had no listener — log-shipper,
  device-telemetry-prune, yomi-mddb-digest and all ops-bank consumers were
  dead. **I restarted it manually; `/health` 200 within seconds.**
- **mddb-cms (74G) root cause is NOT doc mass.** Using the 12-15 nightly
  backup (`mddb-cms-20261215-0230.db.gz`) I ran a scratch `mddbd` on
  idc03 and probed `/v1/aggregate` per collection: only **~390k docs
  total — job-runs 367,303 (94%), infrastructure-ssot 19,284, everything
  else <2k**. Live `/v1/stats` never answers (>15min pending); the
  aggregate endpoint is the working probe (~23s on job-runs).
- **Compaction measurement (decisive):** `mddbd -compact-db` on the 12-15
  backup copy: **23.17G → 8.97G (live:total = 38.7%, ~61% dead pages)** in
  ~20min. Extrapolated to the live 74G bank (~+20% docs since): output
  est **~10-15G — fits easily in current free space; reclaims ~60G**.
- **The scheduled compact lane can never run it:** `mddb-cms-compact`
  (Mon 07:00, tony_dell/ansible) gate-skipped on 12-14 and needs
  `free >= 1.2×DB + 10GiB ≈ 99G` — unreachable on a 290G disk holding a
  74G db. The gate keys on input file size; bbolt output ≈ live data only.
- **cms is also an availability problem now:** 74G db saturates all 4
  search slots → `/health` starves → wedge-watchdog restart loop
  (~08:38, ~08:58 restarts; probing FAIL at 09:10-09:14 in cooldown).

## What I changed / executed

- `systemctl --user start mddb-ops.service` on idc03 → :11026 healthy.
- Ran `scripts/mddb/mddb-backup-offload.sh` (declared job, dry-run first):
  offloaded+pruned 3 files / 7GiB to `idc02:~/mddb-backups-idc03` after
  remote size-match → `~/mddb-backups` 17G→9.5G.
- Diagnostic scratch (`/tmp/cms-scratch`, 32G total) **fully removed**
  after measurement — verified gone.
- Worktree commits on `dispatch/20261218-085045-...` (not pushed):
  - `docs/ssot/jobs/infrastructure/2026-12-18-idc03-disk-mddb-growth.yml`
    — full incident report (state, actions, per-collection table, decision).
  - `docs/ssot/infrastructure/ssot.mddb-retention.yml` — compaction
    section: cms headroom-gate infeasibility, dead-page finding,
    aggregate-probe recipe, manual-compact escape hatch.

## Result vs done-when

- `df /` >10% free: **59G free / 80% used — met** (was 0 free at ~08:35).
  "Sustained" depends on the cms decision below — at ~10G/day churn the
  file regrows but weekly compact (once feasible) bounds it.
- Fleet job failures: recovering — failed units 59→50 and dropping as
  timers refire; all three mddb banks `/health` = healthy.
- Retention policy in SSOT: **documented** (was already declared; updated
  with today's findings + the headroom-gate gap).

## Pending decision (board request `mddb-cms-is-74g-but-only-39-is-live-data-bf5061`)

Raised on the card with options; **recommended `compact-cms-now`**:
manual Procedure-C (`mddbd -compact-db`, docs/kb/mddb-prune-compact.md)
on live mddb-cms — ~1-1.5h cms downtime, est output ~10-15G, reclaims
~60G, fixes the wedge root cause. Alternatives offered: wait-for-tony,
free-space-first (move restic-offsite 42G→idc02). No answer yet at
session end — if approved later, the runbook is Procedure C verbatim;
the scratch test proved the lane works end-to-end on this exact image.

## How to verify

- `ssh idc03 'df -h /; curl -s localhost:11026/health'` — 59G free, ops healthy.
- `ls ~/mddb-backups` on idc03 — 3 files / 9.5G; idc02 has the offloaded 3.
- Card comms on `idc03-disk-full-mddb-growth` — full findings thread.
- `docs/ssot/jobs/infrastructure/2026-12-18-idc03-disk-mddb-growth.yml`.

lessons:
  - mddb-ops-daily-restart converts a disk-full window into a multi-hour outage: restart stops the container then podman can't start it (status=125), unit stays failed, no retry. Watch failed mddb-ops.service, not just df.
  - bbolt deletes never shrink the file — retention sweeps stop growth but byte reclaim needs compaction, and the compact lane's 1.2x+10GiB gate means a bank bigger than ~free/1.2 can never compact in place. Plan headroom before the DB outgrows the disk.
  - A nightly .db.gz backup is a valid offline-analysis source: gunzip + scratch mddbd (--memory cap) gives per-collection stats AND a real compact-size measurement without touching the live db or needing /v1/stats to answer.
  - /v1/stats and empty-query /v1/search on the 74G cms bank are effectively unanswerable (>15min pending / >20s timeout) — POST /v1/aggregate {"group_by":"__none__","limit":1} returns totalDocs in ~23s and is the working probe.
  - mddb containers ignore SIGTERM within 10s on stop — podman rm needs -f / the unit's TimeoutStopSec=70; a manual `podman stop` hangs then SIGKILLs.
