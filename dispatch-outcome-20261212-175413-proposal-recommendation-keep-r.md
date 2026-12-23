# Dispatch outcome — gdrive-dr-backup-tier (2026-12-12)

## What changed

Implemented Tony's FINAL split-by-geography topology (card comms 17:56 +
17:58 scope addition), superseding the earlier hub-and-spoke proposal.
Commit `a131ef504e0` on `dispatch/20261212-175413-proposal-recommendation-keep-r`
(32 files, +2161/-45). NOT pushed, NOT deployed — dispatch rails.

### Topology shipped

- **Remote VPS (idc02/idc03/con01)**: `RESTIC_REPOSITORY =
  rclone:gdrive:chaba-restic/<host>` as PRIMARY via new
  `restic_repo_url` host var (ansible/inventory/hosts.yml). con01 is a
  NEW `restic_backup` member @04:50. fleet-restic role preflights the
  rclone binary + configured `gdrive:` remote and hard-refuses apply
  without it.
- **LAN hosts (tony-omen/tony-macbook/mn01)**: unchanged sdb primary
  `sftp:tony@tony-dell:/dell-backup/restic-fleet/<host>`.
- **tony-dell**: `/dell-backup/restic` primary unchanged.
- **Mirror job** `scripts/ops/restic-gdrive-mirror.sh` on tony-dell
  06:45 nightly: S2G legs (`restic -r <gdrive> copy --from-repo <src>
  latest` for tony-dell + 3 LAN repos), G2S legs (pull remote gdrive
  primaries -> `/dell-backup/restic-fleet-gdrive-mirror/<host>`),
  fleet-policy forget/prune on dest repos, weekly Sunday
  `restic check --read-data-subset=2%` on EVERY gdrive repo, plus
  rsync-pull->`rclone sync --checksum` file-tier legs (mddb-backups,
  secrets-backup, obsidian-vault, ansible-inventory). Explicit leg
  lists (env-overridable) so frozen legacy repos can never be rewritten.
  Includes an sdb-mount guard so g2s/staging never writes to rootfs.
- **Restore drill** `scripts/ops/restic-restore-drill.sh`: quarterly
  (Jan/Apr/Jul/Oct 1st 06:30), restores smallest fitting latest snapshot
  to /dev/shm, sha256-verifies 25 sampled files against `restic dump`,
  posts PASS/FAIL/SKIP to card comms via board-api.
- **backup-verify.yml**: probe learned `rclone:` repos + declared-repo
  merge; `max_age_hours` freshness bound; new `retired` verdict
  (reported, excluded from findings) for frozen legacy
  `/dell-backup/restic-fleet/{idc02,idc03}`; declared repos cover
  gdrive primaries, g2s mirrors, s2g mirrors.
- **ssot.jobs.yml**: fleet-restic entries rewritten (idc02/idc03 renamed,
  con01 + tony-macbook entries ADDED — macbook closes a gap flagged
  since 2026-12-07), remote/LAN-full timeouts raised to 2h; 466 jobs;
  rendered units for tony_dell, idc02, idc03, con01, macbook.
- **Docs**: `docs/kb/restore-runbook.md` (per-class restore incl. both
  repo shapes), job trail
  `docs/ssot/jobs/infrastructure/2026-12-12-gdrive-dr-backup-tier.yml`.

### Deploy gates (operator-side, not done per dispatch rails)

1. Secrets flow: `rclone.conf` with `gdrive:` remote + `RESTIC_PASSWORD`
   in `restic-fleet.env` on idc02/idc03/con01.
2. `ansible-playbook playbooks/fleet-restic.yml --limit idc02,idc03,con01 -e restic_apply=true`
3. `ansible-playbook playbooks/restic-gdrive-mirror.yml --limit tony-dell -e restic_gdrive_apply=true`
4. Install rendered systemd units on the 5 hosts.

## Verification done

- `bash -n` clean on all 4 touched/new scripts.
- All touched YAML parses; both embedded python blocks in
  backup-verify.yml compile; `ansible-playbook --syntax-check` clean on
  fleet-restic.yml, restic-gdrive-mirror.yml, backup-verify.yml.
- `render-jobs.py --check`: OK 466 jobs / 8 hosts; units rendered.
- Pre-commit SSOT validation passed.

## How to verify after apply

- `restic-gdrive-mirror.sh --preflight` on tony-dell reports per-leg
  repo/env/password state.
- First remote backups create fresh gdrive repos; first g2s pull
  populates `/dell-backup/restic-fleet-gdrive-mirror/*`.
- `backup-verify.yml` shows `rclone:` primaries fresh <26h and
  `retired` verdicts on the legacy repos.

lessons:
- restic's rclone: backend (`rclone serve restic --stdio`) is the only
  safe way to put repos on gdrive — raw rclone sync corrupts them (no
  atomic rename), in both push and pull directions.
- Explicit leg lists beat auto-discovery once topology is decided:
  auto-discover would have resurrected frozen legacy repos as second
  writers into the now-direct gdrive repos.
- Plain-scalar YAML hates `word: ` inside values — `rclone:gdrive:...`
  and `(rclone: repos)` in names/notes need quoting (bit 3x this
  session: ssot.jobs names x3, fleet-restic task names x3).
- RESTIC_FROM_PASSWORD default makes gdrive repos zero-config: same
  fleet password unlocks src and rclone: dst sides.
- A registered ansible var captured BEFORE an apt install is stale —
  re-check binary+remotes after install or the remote assert is
  silently skipped (fixed in restic-gdrive-mirror role).
