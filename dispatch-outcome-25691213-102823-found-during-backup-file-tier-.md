# Dispatch outcome — gdrive-mirror-staging-orphan-accumulation

## What changed

Applied fix option (a) from the card spec: ssh-type sync legs in
`scripts/ops/restic-gdrive-mirror.sh` now pull with `rsync -a --delete`
instead of `rsync -a`, so `/dell-backup/gdrive-mirror-staging/<name>/`
mirrors the producer exactly. Files deleted upstream are removed from
staging and — because the follow-on `rclone sync --checksum staging ->
gdrive:chaba-*` already deletes dst files missing from src — are also
removed from gdrive on the same run.

Commit: `1f3d81538f2` on `dispatch/25691213-102823-found-during-backup-file-tier-`
(3 files, +31/-15). Not pushed (per dispatch rules).

Files:
- `scripts/ops/restic-gdrive-mirror.sh` — `rsync -a --delete --timeout=300`
  in `sync_leg()` + header/inline comments documenting the semantics.
- `scripts/ops/restic-restore-drill.sh` — two comments updated: the drill
  still tolerates orphans (pre-existing gdrive objects linger until the
  next mirror run purges them) but the "rsync has no --delete" claim is
  now historical, not current.
- `docs/ssot/infrastructure/ssot.jobs.yml` — restic-gdrive-mirror job
  note updated to describe the `--delete` mirror semantics.

## Consumer check (spec requirement)

Verified `/dell-backup/gdrive-mirror-staging` has no other consumers:
repo-wide grep shows only `restic-gdrive-mirror.sh` writes/reads it
(ansible role creates the dir; env template exposes
`RESTIC_GDRIVE_STAGING`). `restic-restore-drill.sh` mentions staging only
in comments — it verifies against the gdrive dst via `rclone lsjson`,
never the staging dir. No unit, playbook, or script reads staging
directly. `--delete` is safe.

## Result / expected behavior

- Next scheduled mirror run (tony-dell, 06:45) will purge existing
  staging orphans AND their gdrive counterparts automatically — no
  manual cleanup needed. The `mddb-20261122-0230.db.gz`-class orphans in
  `gdrive:chaba-mddb-backups` disappear on that run.
- This restores the bound that `mddb-backup-remote-retention.sh` was
  supposed to enforce on the gdrive hot tier.

## Deployment note

The live unit is ansible-managed (`playbooks/restic-gdrive-mirror.yml`,
role `restic-gdrive-mirror`, gated `-e restic_gdrive_apply=true
--limit tony-dell`). The script change reaches tony-dell only via that
converge — until then the live `~/.local/bin/restic-gdrive-mirror.sh`
still runs the old no-delete rsync. **Tony action needed:** run the
ansible converge to activate the fix.

## How to verify

1. Converge: `ansible-playbook ansible/playbooks/restic-gdrive-mirror.yml -e restic_gdrive_apply=true --limit tony-dell`
2. Next run: `grep 'rsync' ~/var/log/restic-gdrive-mirror.log` or check
   staging dir — orphan files (e.g. old `mddb-*.db.gz` not present on
   idc02:~/mddb-backups-idc03) should be gone from both staging and
   `rclone lsf gdrive:chaba-mddb-backups`.
3. `bash -n` clean; SSOT validation passed in pre-commit.

lessons:
- rclone sync already deletes dst files absent from src — the orphan bug
  was purely the staging rsync lacking --delete; fixing the pull fixes
  both tiers in one pass.
- A "staging cache" that outlives its source is not a cache — treat
  pull-staging dirs as exact mirrors or they silently become an
  append-only archive.
