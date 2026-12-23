# Dispatch outcome — mddb-backup-embed-leg-in-container-verif-a95aad (MEM-1919)

## Task

idc02 `mddb-backup` embed leg (:11028, ~13G bbolt DB on HDD) stalled in the
in-container `verifyDatabase` during the 2.19.14 rollout pre-backup — the
verify child read 0 bytes for 6+ min. Tonight's 03:30 run was the first full
backup on 2.19.14 and risked the same stall. Decide between (a) staged-.tmp +
host-side verify, (b) async verify, (c) bigger timeout. Prefer (a) if
`gzip -t` + size sanity suffices.

## Decision: option (a)

The staged `/app/backups/<name>.tmp-*` file is already a complete, fsynced,
consistent bbolt copy — `backupFile` finishes the copy before the verify
child starts, and the server only renames after verify. On idc02's HDD the
in-container bbolt page-walk is the slow part, not the copy. Host-side
`gzip -t` + an ISIZE (uncompressed-size mod 4G) cross-check against the
staged size catches torn pulls; this is exactly what the rollout runner did
manually for the pre-backup (`gzip -t` OK, 2.3G).

## What changed (commits on dispatch branch, not pushed)

- `stacks/idc02/mddb-backup/mddb-backup.sh` — NEW canonical script (adapted
  from `stacks/idc03/mddb/mddb-backup.sh`):
  - `INSTANCES="mddb-ops:11025 mddb-embed:11028"` (old host-local script had
    embed removed as "retired" 2026-11-25 — stale, container is back on
    `localhost/mddb:2.19.14-merge`).
  - Wall-clock deadlines (`RENAME_WAIT_S`/`RENAME_GRACE_S`/`STABLE_POLLS`/
    `POLL_S`) instead of poll counts — podman execs take minutes on a loaded
    HDD.
  - Staged-.tmp fallback: once the `.tmp` size is stable across 3 polls and
    300s rename grace expires, stream `gzip -1 -c` inside the container
    (only ~2.3G crosses the pipe vs 13.7G raw), then `gzip -t` + ISIZE check
    in `accept_gz`.
  - `clear_backups` removes `/app/backups/*` and kills leftover
    `MDDB_INTERNAL_VERIFY_DB` children — the child holds the deleted inode
    open, which matters on a ~96%-full disk.
  - Filecopy fallback (`podman cp` + open-verify in throwaway container)
    capped at `MDDB_BACKUP_FILECOPY_MAX_BYTES=2G` — embed's 13G cannot fit
    and would thrash; fails fast to the alert path instead.
- `stacks/idc02/mddb-backup/README.md` — NEW: flow, deploy (`scp ...
  idc02:~/mddb-backup.sh`), state dirs, disk-pressure notes.
- `docs/ssot/infrastructure/ssot.jobs.yml` — idc02 `mddb-backup` note
  (~line 5465) documents the MEM-1919 change (committed by the session
  auto-compaction sweep as `2dda6118999`; content verified intact).

Deployed live: `~/mddb-backup.sh` on idc02 replaced (previous script was
the Nov-25 host-local one, sha `be62cd8e445163b1ccc1c5c05c23e44e`, which
had embed removed as "retired"; a `.bak-20261125-143311` copy also exists
on the host).

## Live verification (manual `systemctl --user start mddb-backup.service`, fired 17:28 +07)

- mddb-ops leg: `mddb-ops-20261206-1728.db.gz` (81M) — native path,
  server-verified rename, pulled + `gzip -t` + ISIZE OK.
- mddb-embed leg: `/v1/backup` staged
  `mddb-embed-20261206-1728.tmp-N3LAJTH22JYVYO3VAQTBLJFNSN`
  (13,741,158,400 B) in container `/app/backups`; in-container verify
  stalled as predicted → script took the staged-.tmp path after the
  stability+grace window. In-container `gzip -1 -c` stream pull to
  `~/mddb-backups/mddb-embed-20261206-1728.db.gz.tmp` (~55 min at
  ~0.5–1 MB/s under load 14–21 from ollama/embed queue).
- RESULT: PASS — service exited 0 at 18:37:20 +07
  (`Result=success`, `ExecMainStatus=0`). Journal:
  `backup ok (staged .tmp, host-verified): mddb-embed-20261206-1728.db.gz
  (2.4G)`. Independent re-check: `gzip -t` on the final file OK
  (2,516,049,387 B). Embed leg end-to-end ~68 min — the job timeout is
  `infinity` and the run starts 03:30, so tonight's scheduled run has
  ample headroom; the stall that would have burned hours in the
  in-container verify is gone.

## How to verify

- `ssh idc02 'ls -l ~/mddb-backups/mddb-embed-20261206-1728.db.gz && gzip -t ~/mddb-backups/mddb-embed-20261206-1728.db.gz && systemctl --user show mddb-backup.service -p ExecMainStatus,Result'`
- Journal: `journalctl --user -u mddb-backup.service` shows
  `backup ok (staged .tmp, host-verified)` for embed and
  `backup ok (native, server-verified)` for ops, exit 0.
- Tonight's 03:30 timer run uses the same `~/mddb-backup.sh` — no further
  action needed.

## Risks / follow-ups (not blocking)

- idc02 `/` is ~94–98% full. The embed leg peaks at staged tmp (~13.7G in
  container layer) + `.gz.tmp` (~2.3G host). Safe cleanups flagged in the
  stack README (`~/.local/share/mddb-backups` 6.3G stale, orphan
  `~/.config/containers/mddb/data` 5.2G, `gracious_sanderson` leftover,
  `~/.cache/nest-worker` 72G is ACTIVE takeout scratch — do not touch).
- No `install.sh` added: this stack deploys a host-local script via `scp`
  (same pattern as `stacks/idc03/mddb/`); the systemd units live on the
  host and are rendered from `ssot.jobs.yml`.
- `VERIFY_IMAGE` still references `localhost/mddb:2.15.4-lsn` for the
  filecopy path (inherited from idc03 script); embed never reaches it due
  to the 2G cap, mddb-ops is small enough that the native path always
  wins. Left as-is to match idc03.

lessons:
- Devin CLI auto-compaction commits dirty worktree files under a "Compaction summary" message — check `git status`/`git log` after a context summary; the content survives but the message won't describe it.
- `/v1/backup` staged `.tmp` + host-side `gzip -t`/ISIZE is a complete substitute for the in-container verify on HDD-bound hosts — the staged file is fsynced before verify starts, so stable size = complete copy.
- Killing the `MDDB_INTERNAL_VERIFY_DB` child after pulling the staged file matters on near-full disks — it holds the deleted inode open.
- idc02 `~/.cache/nest-worker` is 72G of ACTIVE takeout scratch — do not touch during disk-pressure cleanups.
