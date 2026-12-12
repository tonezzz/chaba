# Dispatch outcome — idc02-disk-92-after-absorbing-idc03-mddb-1a726c

Card: idc02 disk retention decision after absorbing idc03's mddb backup
offload. Investigated live over ssh (idc02, idc03, tony-dell; con01
probed locally). Full writeup committed at
`docs/ssot/jobs/mddb/2026-12-12-idc02-mddb-archive-retention.yml`.

## What was found

- **`~/mddb-backups-idc03` growth policy: none for nightly files.** The
  weekly `mddb-backup-offload` (idc03 -> idc02) rsyncs every file beyond
  KEEP_LOCAL=1 per instance and prunes only the idc03-local copy after
  size verification — the remote dir is append-forever (56G/21 files,
  ~20-40G/week inflow while idc03's mddb DBs regrow). `*-pre-*` upgrade
  snapshots ARE governed separately by `mddb-pre-upgrade-prune`
  (7d soak + rollout-cards-closed). The `MIN_FREE_GB=20` headroom guard
  will start skipping offload runs as idc02 fills, which re-accumulates
  idc03's local backups — a two-host deadlock path within weeks.
- **idc02 restic-offsite-equivalent: exists, but was broken at probe
  time — fixed live.** Card gdrive-dr-backup-tier flipped
  `RESTIC_REPOSITORY` to `rclone:gdrive:chaba-restic/<host>` on
  idc02/idc03/con01 at ~19:35, but no step ever ran `restic init` on the
  new repos (not in the backup script, fleet-restic role, or mirror
  script). All three hosts' next fleet backups would have FATAL'd.
  I ran `restic init` on all three repos and started
  `fleet-restic-backup.service` manually — first snapshots verified on
  all three (idc02 snapshot 4352482b @20:10, ~87MiB rebuild set;
  `containers/*/data` is excluded so live DBs stay out of restic). The
  56G archive itself gets its gdrive copy via tony-dell's leg-C
  rclone-sync (`idc02:~/mddb-backups-idc03 -> gdrive:chaba-mddb-backups/`),
  first scheduled run Sun 2026-12-13 06:45 — armed but not yet proven.
- **Journal/docker reclaim: mostly a mirage.** System journal 1.0G
  needs sudo (none on idc02); podman "7.2G reclaimable" is mostly
  shared-layer accounting — only ~0.4G safely removable
  (notebooklm-rest unused; playwright 2G is in use by running vcast
  containers). Real candidates needing Tony's ok: ~4G stale /tmp
  scratch (takeout-x, jev-retrain x3, ckpt.tgz — left in place),
  67 dispatch worktrees ~33G (weekly cleaner retains 7d, may lag at
  current dispatch volume), web-srv yt-corpus+yt-cache 12.7G.
- **Disk state:** idc02 / went 97%/11G free -> 90%/31G free during the
  probe (~12G freed externally mid-session; source unidentified).
  idc03 / is healthy at 55%/133G free.

## Actions taken

- `restic init` on `rclone:gdrive:chaba-restic/{idc02,idc03,con01}` +
  manual `fleet-restic-backup.service` run on all three — verified
  snapshots exist (completes the approved gdrive-dr-backup-tier apply).
- Posted findings comms on this card and on `gdrive-dr-backup-tier`
  (repo-init gap + fix).
- Raised a board request on this card: retention option A (recommended:
  newest-7-per-instance or 14d + 40G cap, remote-prune in offload
  script after gdrive mirror verifies) vs B (aggressive — blocked on
  sync->copy leg change since rclone sync propagates deletes) vs C
  (status quo — rejected).
- Committed `docs/ssot/jobs/mddb/2026-12-12-idc02-mddb-archive-retention.yml`
  on the dispatch branch (not pushed).

## How to verify

- `ssh idc02 'df -h /; ls ~/mddb-backups-idc03 | wc -l'` — 21 files/56G.
- `ssh idc02 'set -a; . ~/.config/secrets/restic-fleet.env; set +a;
  restic snapshots'` — 1+ snapshots on the gdrive repo.
- Tomorrow: `rclone lsd gdrive:chaba-mddb-backups/` on tony-dell should
  show the archive; g2s pull-mirror repos under
  `/dell-backup/restic-fleet-gdrive-mirror/` populate.
- Board: request `retention-policy-for-idc02-mddb-backups-a81989` on
  this card awaits Tony's A/B/C answer.

lessons:
- restic `rclone:` backend repos are NOT auto-created by `restic
  backup` — any repo-URL migration must include an explicit `restic
  init` step; check for it before declaring a backup-tier cutover done.
- `podman system df` "reclaimable" overstates safe image reclaim —
  diff `podman images` vs `podman ps -a` images; shared layers and
  running containers hold most of it.
- `journalctl --vacuum-*` as the user frees 0B when archives live in
  root-owned /var/log/journal — needs sudo; check `sudo -n` first.
- rclone `sync` (not `copy`) on the gdrive file-tier means pruning the
  idc02 source deletes the gdrive mirror too — retention decisions on
  the source propagate offsite automatically.
