# Dispatch outcome — kk-external-drive-gdrive-backup (verify_only)

Session: devin-task-25691205-070632-drive-dev-sda1-data-kk-kak-1tb on tony-dell,
2026-12-05 ~07:06–07:2x +07. Card: `kk-external-drive-gdrive-backup` (OPS-1554).

## What was verified (live, not memory)

- **Drive is physically absent from tony-macbook.** `lsblk` shows only
  nvme0n1/zram/snap loops; `lsusb` shows root hubs + an Apple Mobile Device
  + Realtek USB-LAN — no Ugreen enclosure (VID 174c:225c); no exfat mount,
  `/mnt/kk-exfat-ro` empty. Macbook rebooted ~2026-12-04 17:42 (+07) and the
  drive never re-enumerated. Board request raised for a physical replug.
- **Drive dest consolidated to one tree.** `gdrive:KK-External-Backup/`
  now holds only `.speedtest/`, `.speedtest-manifest/` (Dec-01 rclone
  speedtest junk) and `current/` = **4,367 objects / 90.957 GiB** — partial
  (~37% of ~249 GiB expected). The `2026-11-30/01_Irreplaceable` manifest
  copy was consolidated into `current/` by an unrecorded actor (the
  opencode curious-knight session was archived 2026-12-01 18:37, before the
  Dec-02 reconnect — so not it). `2026-11-30/` verified 0 objects and was
  purged (folder marker only, no data loss).
- **Weekly job armed and safe.** `kk-external-backup.timer` (user):
  Sun 06:00 +07, Persistent, next **2026-12-06 06:12:51**. Absent-drive
  skip path proven (2026-12-01 19:01 run logged "skip (drive absent)",
  rc=0). Last real run FAILED 2026-12-01 21:01 rc=1 (drive died mid-copy,
  11,794 file errors). No rclone backup process running now.
- **Open items resolved by design:** (2) non-irreplaceable tiers ARE
  covered — the weekly script copies the whole drive minus hf-cache (~82G)
  + junk, broader than the manifest; (4) the /tmp manifest is gone
  post-reboot but obsolete — the script traverses live, no manifest needed.

## Found / fixed

- **FALSE POSITIVE:** `timer-alert-tony-macbook-kk-external-backup` was
  auto-closed 2026-12-04 17:48 "[auto-resolved] last run result=success" —
  ~6 min after the macbook reboot. Post-reboot `Result=success` is the
  never-run default in systemd, not a real run; the service's last actual
  run is still the Dec-01 failure. Filed **OPS-1761
  (timer-sentinel-postreboot-false-heal)**: `_heal_reason` in
  `scripts/ada/timer-sentinel.py` needs a real-run-since-failure check
  (e.g. ExecMainExitTimestamp recency).
- Updated `ansible/playbooks/kk-external-backup.yml`: replaced the stale
  "moveto 2026-11-30/01_Irreplaceable → current/" reminder (consolidation
  already happened) with the verified dest-tree state.
- Wrote `docs/ssot/jobs/ops/2026-12-05-kk-external-backup-verify.yml`.
- Card comms posted; board request raised (physical replug needed).

## How to verify

- `ssh tony-macbook 'findmnt /mnt/kk-exfat-ro; lsblk; lsusb; systemctl --user list-timers kk-external-backup.timer; tail ~/var/log/kk-external-backup.log'`
- `ssh tony-macbook '~/.local/bin/rclone size gdrive:KK-External-Backup/current'`
- `curl -s https://idc03.taila0626a.ts.net:10000/card/kk-external-drive-gdrive-backup`

## Blocker / next step

Physical: replug or replace KK's drive enclosure/cable on tony-macbook
(4+ USB dropouts; currently not enumerated at all). Once mounted, the next
timer run (or `systemctl --user start kk-external-backup.service`)
auto-resumes the remaining ~160 GiB via `copy --update` dedup. A green run
= initial backup complete. Real `fsck.exfat` still deferred until after the
Drive copy verifies.

lessons:
- timer-sentinel auto-heal trusts per-boot `Result=success`; after any reboot, never-run units look healed — check ExecMainExitTimestamp/last-trigger before closing (OPS-1761).
- `rclone moveto` of a dated tree into an existing `current/` leaves the parent dated dir as an empty shell — verify `rclone size` = 0 objects before purging.
- "tony-macbook" runs Ubuntu (snap/systemd --user/udisksctl), not macOS — no system_profiler/ioreg; use lsusb/lsblk/findmnt.
