# Dispatch outcome — idc02 disk 97% host-status check

Card: `idc02-disk-97-12g-free-backup-container-a7a6d2` (OPS-2225)
Date: 2026-12-12 · Runner: tony-macbook · Branch: dispatch/20261212-195755-2026-12-12-host-status-check-i

## Result

idc02 `/` went **279G/290G (97%, 11G free) → 260G/290G (90%, 31G free)**.
~20G reclaimed, all verified before any delete. The remaining structural
issue — `~/mddb-backups-idc03` (56G) has **zero retention** — is raised to
Tony as board request `idc02-archive-retention-policy` with three options
(recommended: ship-through to gdrive, keeping ~14d hot on idc02).

## What was found (retention vs idc03 source of truth)

- `~/mddb-backups-idc03` (56G, 21 files Nov-22→Dec-12): offload
  destination for idc03's `mddb-backup-offload.sh`. The script verifies
  remote size then prunes **only the idc03-local copy** — nothing ever
  prunes idc02. Inbound ~5-13G/day when idc03 backups succeed; the
  `MIN_FREE_GB=20` guard will self-skip once idc02 drops below ~20G free
  (~2-3 days runway at current free space).
- It is the **sole deep archive** of verified `.db.gz` dumps: idc03's
  `fleet-restic-backup` rebuild set covers `~/.config/*` + `~/.local/bin`
  etc. but NOT `~/mddb-backups`; idc03 local keeps newest-1/instance
  (KEEP_LOCAL=1) after the same-day retention-tighten (KEEP_COPIES=2,
  CAP_GB=40).
- idc03's own backup chain is already stale: newest local dumps are
  Dec 9-11 (Dec-12 run failed under disk pressure).
- `~/mddb-backups` (14G): idc02's own nightly backups (mddb-ops:11025 +
  mddb-embed:11028), `mtime +2` retention — policy-compliant. Deleted one
  3.3G straggler beyond retention.
- `~/.local/share/mddb-backups` (6.3G): **orphaned** — two uncompressed
  `.db` dumps (Nov-20/24) from the pre-`~/mddb-backups` era. The daily
  `gdrive-backup` job targets this dir with KEEP=2; the two files were
  permanently "newest-2" so the job no-op'd for weeks. Uploaded
  size-verified to `gdrive:backups/mddb/`, then deleted (dir removed —
  the gdrive-backup job now aborts daily on missing SRC; fold its
  retirement/replacement into the retention decision).
- `~/.config/containers/mddb/data/mddb.db` (5.2G): **orphaned** leader
  DB (uid 100999, last write Nov-30, no container/unit — flagged in
  `stacks/idc02/mddb-backup/README.md` since Dec-6). Read via
  `podman unshare`, gzipped, uploaded to
  `gdrive:backups/mddb/mddb-orphan-idc02-leader-20261130.db.gz`
  (size-verified), data dir deleted.
- Suspect artifact kept: `mddb-backups-idc03/mddb-20261122-0230.db.gz`
  is valid gzip but only 658MB uncompressed — too small for the leader
  bank; likely a truncated dump offload shipped anyway. 107MB, kept but
  not restore coverage.
- `dailyaidecheck.service` failed — confirmed expected: `aideinit
  --init` full re-baseline still running (~8h, ~125% CPU on HDD).
- Podman: 11 unused images removed (13.47G→6.76G); volumes left alone
  (lab DBs, only ~1.5G). `~/CascadeProjects` 46G is mostly ~67 dispatch
  worktrees (~33G) — `dispatch-wt-clean.timer` handles them Sunday.
- mddb-ops :11025 + mddb-embed :11028 `/v1/health` both `healthy`
  post-cleanup.

## Actions taken on idc02

1. `podman rmi` 11 unused images → −6.7G (kept locally-built
   `notebooklm-rest`; all running containers untouched).
2. Deleted `~/mddb-backups/mddb-embed-20261209-0330.db.gz` → −3.3G.
3. rclone copyto + `rclone lsjson` size-verify → delete: two orphaned
   `.local/share/mddb-backups/*.db` → −6.4G.
4. `podman unshare cat | gzip -1` → rclone → verify → `podman unshare
   rm` orphaned leader `mddb.db` + rmdir data dir → −5.2G.

## Deliverables

- Trail doc: `docs/ssot/jobs/mddb/2026-12-12-idc02-backup-archive-audit.yml`
  (committed `1e0e6bd` on dispatch branch).
- Board: progress + outcome comms; request
  `idc02-archive-retention-policy` (options: ship-through ★ / cap /
  status-quo).
- gdrive: `backups/mddb/mddb-20261120-0230.db`,
  `mddb-20261124-0230.db`, `mddb-orphan-idc02-leader-20261130.db.gz`.

## How to verify

- `ssh idc02 'df -h /'` → ~90%, ~31G free.
- `ssh idc02 'rclone lsjson gdrive:backups/mddb --include "mddb-2026112*"'`
  → three new objects with matching sizes.
- `ssh idc02 'podman system df'` → images ~6.8G.
- `curl :10000` card comms show the request + outcome.

## Open items (not done — need Tony/decision)

- Archive retention policy for `~/mddb-backups-idc03` (request pending).
- `gdrive-backup` job on idc02 is now dead config (SRC deleted) — retire
  or repurpose as part of the ship-through option.
- `~/CascadeProjects` worktree GC runs Sunday; `.cache`/`.npm`/`.hermes`
  (~15G) available via disk-remediate if more headroom needed.

lessons:
- gdrive-backup.sh KEEP=N is global-newest-N, not per-instance — a dir
  that stops receiving files keeps its last N forever and silently
  never offloads; check SRC dirs still have a producer before trusting
  the job.
- Rootless-podman container data dirs can be uid-100999 mode-600 —
  `podman unshare cat|gzip` reads them without sudo; same for `rm`.
- The idc03→idc02 mddb offload prunes only the SOURCE side; the
  destination needs its own retention or it becomes a write-only
  archive that eats the receiver's disk.
- fleet-restic-backup's default path set excludes ~/mddb-backups — do
  not assume restic covers dump history; verify PATHS/FLEET_RESTIC_FULL_HOME
  per host before calling a backup tier redundant.
- rclone `lsl` takes a single path — use `lsjson --include` for
  per-file size verification of specific objects.
