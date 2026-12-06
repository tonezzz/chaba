# mddb-backup (idc02)

Nightly backup job for idc02's local mddb instances, rendered by
`ssot.jobs.yml` job `mddb-backup` (host idc02, `03:30`,
`mddb-backup.timer`/`.service` → `%h/mddb-backup.sh`).

## Files

- `mddb-backup.sh` — CANONICAL copy of `~/mddb-backup.sh` on idc02
  (deploy: `scp stacks/idc02/mddb-backup/mddb-backup.sh
  idc02:~/mddb-backup.sh`). Covers `mddb-ops:11025` and
  `mddb-embed:11028`; `MDDB_BACKUP_INSTANCES` overrides the list.

## Backup flow

1. `GET /v1/backup?to=<name>` — server streams a consistent bbolt copy to
   `/app/backups/<name>.tmp-<rand>`, fsyncs, then runs a full
   `verifyDatabase` child (bbolt page walk, `MDDB_VERIFY_TIMEOUT=6h`)
   before renaming to `<name>`.
2. The script polls for the verified rename (`RENAME_GRACE_S`, default
   300s). If the server verify stalls — observed on the ~13G embed DB on
   this HDD, MEM-1919 — it pulls the staged `.tmp` once its size is
   stable and verifies host-side instead: stream `gzip -1 -c` inside the
   container (only ~2.3G crosses the pipe), `gzip -t`, plus an
   uncompressed-size (ISIZE mod 4G) cross-check against the staged size.
3. Filecopy fallback (`podman cp` live `mddb.db` + open-verify in a
  throwaway container) only for DBs under `MDDB_BACKUP_FILECOPY_MAX_BYTES`
  (2G) — embed's ~13G cannot fit the disk and its open-verify stalls the
  same way.
4. After a staged-.tmp pull, `clear_backups` removes `/app/backups/*` and
  kills leftover `MDDB_INTERNAL_VERIFY_DB` child processes — the child
  holds the deleted inode open, which matters on a ~95%-full disk.

## State

- `~/mddb-backups/` — `.db.gz` generations, `mtime +2` retention
- `~/mddb-backups-tier2/` — legacy tier fed to `gdrive:Chaba-Archive/`
  by the rclone offload job

## Known pressure (2026-12-06)

idc02 `/` is ~96% full. The embed leg peaks at ~staged-tmp (~13G, inside
the container layer) + `.gz.tmp` (~2.3G). Safe cleanups flagged to Tony:
`~/.local/share/mddb-backups` (6.3G stale .db), `~/.config/containers/
mddb/data` (5.2G orphan — no `mddb` container), `gracious_sanderson`
container (mountless 2.18.10-merge leftover), `~/.cache/nest-worker`
(72G — ACTIVE takeout scratch, do not touch).
