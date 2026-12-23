# Restore Runbook — data classes and recovery paths

Card `gdrive-dr-backup-tier` (2026-12-12). Verified-by-surface: every tier
below names BOTH the producer proof and the consumer proof you should
check before trusting a restore.

## Tier map (2026-12-12, split-by-geography — Tony's final decision)

Remote VPS hosts write restic DIRECT to gdrive (their WAN upload beats
the double-hop through home sdb); LAN hosts keep the fast sdb primary
and get a gdrive mirror. tony-dell additionally PULLS the remote hosts'
gdrive repos back onto sdb nightly, so every host's data exists in two
places.

| Data class | Primary | Second copy | Producer |
|---|---|---|---|
| Fleet rebuild set — LAN hosts (tony-omen, tony-macbook, mn01): secrets/systemd/containers/devin configs, ~/.local/bin, ~/bin, ~/.ssh, /etc snapshot | `sftp:tony@tony-dell:/dell-backup/restic-fleet/<host>` on sdb | `rclone:gdrive:chaba-restic/<host>` (s2g mirror) | `fleet-restic-backup.timer` ~04:30–05:30 daily |
| Fleet rebuild set — remote VPS (idc02, idc03, con01) | `rclone:gdrive:chaba-restic/<host>` DIRECT (needs rclone + `gdrive:` remote + `RESTIC_PASSWORD` in `restic-fleet.env`) | `/dell-backup/restic-fleet-gdrive-mirror/<host>` on sdb (g2s pull) | `fleet-restic-backup.timer` 04:30/04:45/04:50 daily |
| tony-dell critical + lab + home | `/dell-backup/restic` on sdb | `rclone:gdrive:chaba-restic/tony-dell` | `dell-restic-critical` 03:30 daily, `dell-restic-lab` 04:30 daily, `dell-restic-home` Sun 02:00 |
| Consolidated offsite (latest-3 critical + fleet) | `sftp:tony@idc03:restic-offsite` | — (subset of above) | `dell-restic-offsite` Sun 06:00 |
| MDDB native backups (`*.db.gz`) | idc03 `~/mddb-backups` (newest-1/instance) + idc02 `~/mddb-backups-idc03` (full offload archive) | `gdrive:chaba-mddb-backups/` | `mddb-backup` 02:30 + `mddb-backup-offload` Sun 10:00 |
| Secrets env tarballs (age-encrypted) | `~/secrets-backup/` on idc02/con01/tony-omen (+tony-dell-m2m) | `gdrive:chaba-secrets-backup/` | `secrets-backup` on idc03 03:00 |
| Ansible vault (`host_vars/*/vault*.yml`) | git repo (GitHub) + every checkout | `gdrive:chaba-vault/ansible-inventory/` | `secrets-vault-sync` hourly (tony-dell) |
| Obsidian/Ada-memory vault tarballs | idc03 `~/obsidian-backups/` | `gdrive:chaba-obsidian-backups/` | `obsidian-vault-backup` 03:00 |
| idc02 mddb dumps (`mddb*.db`) | `~/.local/share/mddb-backups` on idc02 | `gdrive:backups/mddb` (pre-existing job) | `gdrive-backup` 04:30 |

Mirror job: `restic-gdrive-mirror.timer` on tony-dell, nightly 06:45
(ansible role `restic-gdrive-mirror`, script
`scripts/ops/restic-gdrive-mirror.sh`). Two repo directions:

- **S2G** (`slug|src|envfile[|copy_tags]` legs): `restic -r
  rclone:gdrive:chaba-restic/<slug> copy --from-repo <src> latest` for
  the LAN fleet hosts. The tony-dell leg carries `copy_tags
  critical,lab,home` → per-tag `copy --tag <t> latest` + per-tag
  forget + one prune (card
  gdrive-s2g-mirror-copies-only-latest-sna-ab6210): plain `latest`
  resolved to the lab snap after the lab tier went live — critical
  mirroring silently stopped 2026-12-15 — and an untagged forget
  keeps only the newest snap per day/week/month bucket, which would
  evict same-day tiers and the weekly ~66GiB home tier. Explicit
  list — the frozen legacy repos `/dell-backup/restic-fleet/{idc02,idc03}`
  are NEVER s2g sources (they are `retired` in backup-verify).
- **G2S** (`slug|dst|envfile` legs): `restic -r <dst> copy --from-repo
  rclone:gdrive:chaba-restic/<slug> latest` pulling idc02/idc03/con01's
  gdrive primaries into `/dell-backup/restic-fleet-gdrive-mirror/<slug>`.

Both directions run fleet-policy `forget --prune` on the DEST repo and
`restic check --read-data-subset=2%` on EVERY gdrive repo Sundays. gdrive
repos reuse each host's fleet password — `RESTIC_FROM_PASSWORD` defaults
to `RESTIC_PASSWORD`, so `~/.config/secrets/restic-<host>.env` /
`restic-dell.env` on tony-dell unlock BOTH sides.

## 1. Fleet restic (per-host rebuild set)

Two repo shapes depending on host class:

- **LAN hosts** (tony-omen, tony-macbook, mn01): primary
  `/dell-backup/restic-fleet/<host>` on sdb — DR mirror
  `rclone:gdrive:chaba-restic/<host>`.
- **Remote VPS** (idc02, idc03, con01): PRIMARY
  `rclone:gdrive:chaba-restic/<host>` — sdb pull-mirror
  `/dell-backup/restic-fleet-gdrive-mirror/<host>` (nightly g2s leg;
  snapshot times match the primary).

```bash
# LAN host — on tony-dell, list snapshots (primary + gdrive mirror)
set -a; . ~/.config/secrets/restic-fleet-<host>.env; set +a
restic -r /dell-backup/restic-fleet/<host> snapshots
restic -r rclone:gdrive:chaba-restic/<host> snapshots   # needs rclone + gdrive:

# remote VPS host — primary is gdrive; sdb mirror for fast local restore
restic -r /dell-backup/restic-fleet-gdrive-mirror/<host> snapshots
restic -r rclone:gdrive:chaba-restic/<host> snapshots   # the live primary

# restore latest to a scratch dir (repeat --target per top-level path
# if you only want a subtree: restic restore latest --target /tmp/r \
#   --include /home/tony/.ssh)
restic -r <repo> restore latest --target /tmp/restore-<host>
```

Rebuild order after host loss: restore `~/.config/secrets` first (it
contains `restic-fleet.env`, service envs, tokens), then systemd user
units, `~/.local/bin`, `~/bin`, `~/.ssh`, and
`/var/backups/host-etc-snapshot.tar.gz` (extract over /etc selectively).
Verify: `systemctl --user list-timers`, `restic -r <repo> check`.

## 2. tony-dell critical + home (`/dell-backup/restic`)

```bash
set -a; . ~/.config/secrets/restic-dell.env; set +a
restic -r /dell-backup/restic snapshots --latest 5
restic -r /dell-backup/restic restore latest --target /tmp/restore-dell
# DR: restic -r rclone:gdrive:chaba-restic/tony-dell ...
```

The repo holds BOTH legs (critical daily, home weekly) — `latest`
resolves per host+paths grouping; pick the snapshot you need by time/tag
(`restic snapshots` shows tags `dell-critical`/`dell-home` if tagged —
check `restic backup` script for exact tags). Passphrase
`~/.config/secrets/restic-dell.env` — keep an offline copy (it is itself
inside the critical tier; bootstrap problem → the age-encrypted
secrets-backup tarballs + vault are the fallback).

## 3. MDDB native backups

Producer: `mddb-backup.service` on idc03 (02:30, native `/v1/backup` →
`~/mddb-backups/*.db.gz`, three instances mddb/mddb-ops/mddb-cms) and on
idc02 for its own instance. Offload: `mddb-backup-offload.timer` Sun
10:00 → idc02 `~/mddb-backups-idc03` (keeps newest-1 per instance on
idc03). gdrive leg: `gdrive:chaba-mddb-backups/` (mirror of the idc02
archive).

Restore a bank:

```bash
# pick the .db.gz for the instance+date, then on the target host:
gunzip -c mddb-ops-YYYYMMDD-HHMMSS-2.db.gz > /tmp/mddb-ops.db
# point the mddb instance at the restored db (see docs/kb/mddb-ops-split.md
# and the mddb.service unit for the --db path), or use the native
# /v1/restore endpoint if the build supports it.
```

Newest-1-per-instance lives ONLY on idc03 until the next weekly offload
ships it to idc02 (then to gdrive on the next mirror run) — the rolling
window is by design (`MDDB_BACKUP_OFFLOAD_KEEP_LOCAL=1`).

## 4. Secrets

Two complementary tiers:

- **Per-host env files** — inside every fleet restic repo
  (`~/.config/secrets`) and dell critical repo. Restore via §1/§2.
- **age-encrypted tarballs** — `secrets-backup.sh` on idc03 tars
  `.config/secrets .ssh .config/rclone .config/systemd/user` →
  `secrets-<stamp>.tar.age`, pushed to idc02/con01/tony-omen
  `~/secrets-backup/` (14d retention) and mirrored to
  `gdrive:chaba-secrets-backup/`.

```bash
# fetch newest tarball (idc02 copy or gdrive via rclone on tony-dell)
rclone copy gdrive:chaba-secrets-backup/secrets-<stamp>.tar.age /tmp/
age -d -i ~/.config/secrets/backup-age.key /tmp/secrets-<stamp>.tar.age \
  | tar xz -C ~/
```

The private key `backup-age.key` lives inside `.config/secrets` — i.e.
inside the same tarball and inside restic repos. Keep an offline copy of
`backup-age.key` + `restic-dell.env` passwords somewhere outside all
these tiers (paper/offline media) or the whole chain is circular.

## 5. Vault (ansible inventory vault + Ada-memory vault)

- **Ansible vault** (`ansible/inventory/host_vars/*/vault*.yml`) is
  git-encrypted → GitHub is the primary offsite copy; every checkout has
  it. DR mirror: `gdrive:chaba-vault/ansible-inventory/` (nightly rclone
  sync of the tony-dell exec checkout's inventory dir). Vault password:
  `~/.config/secrets/ansible-vault-password` on tony-dell — inside
  secrets-backup tarballs + restic repos. Decrypt:
  `ansible-vault view <file>` with the password file configured in
  `ansible/ansible.cfg`.
- **Ada-memory/Obsidian vault** — nightly tarballs
  `idc03:~/obsidian-backups/obsidian-vault-*.tar.gz` (7d retention),
  mirrored to `gdrive:chaba-obsidian-backups/`. Restore: `tar xz -C
  ~/CascadeProjects/chaba-vault/docs ada-memory`.

## 6. Verification surfaces

- `backup-verify.yml` (read-only): per-repo latest-snapshot age vs
  cadence; `max_age_hours: 26` bounds all daily producers. Declared
  repos cover both directions: `rclone:gdrive:chaba-restic/*` primaries
  for idc02/idc03/con01 (probed where rclone lives — currently via the
  tony-dell mirror leg), `/dell-backup/restic-fleet-gdrive-mirror/*`
  g2s mirrors, s2g gdrive mirrors for LAN hosts, and the frozen legacy
  `/dell-backup/restic-fleet/{idc02,idc03}` repos carry
  `retired: true` — reported but excluded from findings.
- `dell-restic-check.timer` monthly 1st 01:30: `restic check
  --read-data-subset=10%` over all `/dell-backup` repos (primary side).
- `restic-gdrive-mirror.sh` Sundays: `restic check
  --read-data-subset=2%` over each gdrive repo (DR side).
- `restic-restore-drill.timer` monthly first-Sunday 06:30 (was
  quarterly until 2026-12-13, card backup-file-tier-restore-proof):
  restores the smallest latest snapshot to `/dev/shm`, sha256-verifies
  25 sampled files against `restic dump`, and file-tier-verifies the
  newest object of each restic-gdrive-mirror SYNC leg (mddb-backups,
  secrets, obsidian-vault, ansible-vault -> gdrive:chaba-*) against its
  source — streamed md5 pull <=64MiB, stored-hash md5 <=4GiB,
  size+mtime above; source-newer reported LAG not FAIL. Posts
  PASS/FAIL to this card's comms. Log:
  `~/var/log/restic-restore-drill.log` on tony-dell.
- Mirror/sync leg failures → nonzero exit → `timer-alert-*` card via
  timer-sentinel; run metadata via `job-emit` (`emit_run: true` in
  ssot.jobs.yml).

## Known gaps (accepted 2026-12-12)

- For remote VPS hosts the gdrive repo IS the primary — a gdrive outage
  blocks their nightly backup entirely (no sdb fallback writer). The
  g2s pull mirror keeps a local sdb copy for restore, but new snapshots
  can't be produced until gdrive/rclone recovers. Accepted: WAN-direct
  was Tony's explicit topology choice; `fleet-restic-backup.sh` retries
  with backoff and the next timer run resumes.
- Mirror/pull snapshot age tracks the PRIMARY's freshness (copy
  preserves snapshot times) — a multi-day mirror outage is invisible to
  the <26h probe until the next successful copy; run-level failures
  surface via job-emit/timer-alert instead.
- `~/mddb-backups` newest-1-per-instance on idc03 reaches gdrive one
  offload cycle (~1 week) late — rolling local-restore tier by design.
- gdrive mirror repos hold fleet retention (7d/4w/6m), not full
  primary history — `copy latest` nightly.
- `gdrive:backups/mddb` (idc02's own dumps) predates this tier —
  separate job, unchanged.
