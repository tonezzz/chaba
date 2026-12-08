# Dispatch outcome — kb-note-mddb-rollback-to-2-18-10-merge-t-eb755e

## What changed

- New KB note: `docs/kb/mddb-mixed-version-rollback-snapshot.md` (commit
  `2c7bc55c50f` on `dispatch/20261208-212245-context-mem-1884-stage-4-fork-`).
  Covers the MEM-1884 stage-4 finding: the `2.18.10-merge` fork lsn-persist
  marker is not upstream `2.19.14` replmeta format, so any rollback to
  `2.18.10-merge`, a mixed-version replication window, or marker loss makes the
  follower report `fromLSN=0` → leader refuses tail → full snapshot (~13G over
  tailscale at rollout time). Notes that 2.19.14 replmeta markers do not
  downgrade, plus rollback/ordering guidance.
- Placed alongside the other mddb ops notes (`mddb-prune-compact.md`,
  `mddb-backup-binlog-2026-10-03.md`); cross-links the upgrade eval + rollout
  reports.

## Links posted

- Final comms on this card (`kb-note-mddb-rollback-to-2-18-10-merge-t-eb755e`).
- Linking comment on MEM-1884 card `mddb-21914-fleet-rollout` pointing at the
  new note. (board-api returned 503 "write lock saturated" once or twice —
  retried with backoff; both comments confirmed HTTP 200.)

## Verify

- `git show 2c7bc55c50f --stat` → one new file under `docs/kb/`.
- Card comms on both cards via board-api.

lessons:
- board-api `/comment` can 503 "board write lock saturated" under kanban-commit
  races — retry with ~10s backoff; it clears within a few tries.
- For "short runbook note" cards, a dedicated small `docs/kb/mddb-*.md` file
  links cleaner from card comms than burying it in a larger ops doc.
