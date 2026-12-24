# Dispatch outcome — sync-to-hdd NVMe→HDD clone retarget (2026-12-01)

Card: `sync-to-hdd-nvme-hdd-clone-fails-daily-t-95f176` (OPS-1587)
Branch: `dispatch/20261201-182809-sync-to-hdd-nvme-hdd-clone-fai` (commit e54d1673df1)

## Root cause (verified live on tony-dell)

- `nvme-hdd-clone.sh` mounted `UUID=565f7f54-9eec-47ba-8ea3-fd44a98cba78` —
  that was `/dev/sda5`, the untouched pre-migration rollback root kept since
  the 2026-10-20 HDD→NVMe clone (efibootmgr Boot0002 F12 fallback).
- sda was **deliberately repartitioned 2026-11-18** into `rescue-efi` (sda1) +
  `rescue-root` (sda2, 79G minimal Ubuntu rescue OS, UEFI Boot0004) +
  `timeshift` (sda3, 386G) — documented in `ssot.disaster-recovery.yml`
  Host-Level DR (PR #188). sda5 was destroyed; its content was archived to
  restic tag `sda5-archive`. The job has failed every run since (~Nov 18–30).

## Decision: target = sdb1 `/dell-backup` subdir `nvme-root-clone/`

- `/` uses **156G** — sda2 rescue-root (79G) cannot hold it, and is the live
  rescue OS anyway (not a clone target).
- sdb1 (931G, 804G free) is the only viable filesystem — **but its root holds
  `restic/`, `restic-fleet/`, `models/`**, so the clone must live in a
  dedicated subdir; `rsync --delete` onto the fs root would wipe the backup
  repos. The script mounts sdb1 by UUID at `/mnt/hdd-root`, verifies the
  mounted UUID via `findmnt` before rsync, and syncs into
  `/mnt/hdd-root/nvme-root-clone/`.
- Kept (not retired) because the clone is the **only backup of container
  volume data** (`~/.local/share/containers` — postgres/weaviate/mddb) which
  restic home-tier explicitly excludes and timeshift excludes `/home`.
- Consequence: the clone is now a **restore image, not a bootable partition**
  (`/etc/fstab` stays excluded). Boot fallback = rescue OS + restic per the
  2026-11-18 DR design.

## Service enablement fix

`sync-to-hdd.service` had a stray
`/etc/systemd/system/multi-user.target.wants/` symlink (unit has no
`[Install]`, so `systemctl disable` cannot drop it) — it ran at **every boot**
in addition to the weekly timer. Symlink removed directly; service now reports
`static`, timer `enabled`+`active` (`Persistent=true` catches missed runs).
Playbook codifies `enabled: false` + a task removing the symlink.

## Changes (commit e54d1673df1 on dispatch branch)

- `ansible/files/tony-dell/local-bin/nvme-hdd-clone.sh` — new target/mount/verify logic
- `ansible/files/tony-dell/units/sync-to-hdd.service` — description updated
- `ansible/playbooks/tony-dell-base.yml` — `sync-to-hdd.service: false`,
  stray-symlink removal task, resolved-issue comment
- SSOT: `ssot.audit.hosts.yml` (rollback block rewritten for sda rescue
  layout, timer note, stale `known_failed` entry removed),
  `ssot.disaster-recovery.yml` (new "NVMe Clone Image" item),
  `tony-dell-drain-plan.md`, `docs/kb/host-reboot-verification.md`
- Job trail: `docs/ssot/jobs/infrastructure/2026-12-01-sync-to-hdd-clone-retarget.yml`

## Deploy + verification

- ansible-playbook `tony-dell-base.yml` **could not apply**: every `become`
  task fails on tony-dell — "Timeout waiting for privilege escalation prompt".
  Root cause: tony-dell runs **sudo-rs 0.2.13** (Ubuntu 26.04) whose prompt
  format breaks ansible 2.20.1's become plugin. Vault password verified good
  (`sudo -S` works). Filed as card **OPS-1597**
  (`ansible-become-broken-on-sudo-rs-hosts-t-4df119`).
- Deployed surgically instead (same artifacts the playbook would install):
  script → `/usr/local/bin/nvme-hdd-clone.sh` (diff-verified), unit →
  `/etc/systemd/system/sync-to-hdd.service`, wants symlink removed,
  `daemon-reload`.
- `systemctl start --no-block sync-to-hdd.service` at 18:58 — service
  `activating`, rsync running with correct args into
  `/mnt/hdd-root/nvme-root-clone/`, `/mnt/hdd-root` = `/dev/sdb1` verified.
  First seed ~150G to USB HDD (~45–60 min at observed ~45MB/s); "file has
  vanished" notices are normal live-filesystem noise.
- Post-run check: `systemctl status sync-to-hdd.service` should show
  `Result: success`; `journalctl -u sync-to-hdd.service` clean; next timer
  fire Mon 2026-12-07 00:00.

## Adjacent finding (not fixed — out of scope)

`/usr/local/bin/{sync-now,sync-and-shutdown}.sh` + desktop launchers
(`~/.local/share/applications/sync-{now,shutdown}.desktop`) are the
pre-NVMe HDD-backup scripts: they rsync `/home/tony/` →
`/media/storage/backup/`, a mount that no longer exists (fstab entry is
commented out). If launched today, rsync would create that path on the
NVMe root and copy ~100G onto the system disk. Candidates for removal or
retarget in a follow-up.

## Rollback

Revert commit e54d1673df1; on-host: restore prior script/unit files and
re-create the wants symlink if desired. `/dell-backup/nvme-root-clone/` is
inert data — delete to reclaim ~150G.

lessons:
- sda5 (UUID 565f7f54) was the pre-migration rollback root destroyed by the
  2026-11-18 rescue repartition — any job pinning that UUID died with it.
- rsync --delete onto a filesystem root is only safe when the fs is
  dedicated; /dell-backup holds restic repos at its root — clone targets
  there must be subdirectories.
- A systemd unit with no [Install] section can still be force-enabled via a
  hand-made .wants symlink; `systemctl disable` cannot remove it — delete
  the symlink file.
- ansible become is broken on sudo-rs hosts (prompt format mismatch) —
  carded OPS-1597; use ssh + `sudo -S` with the vaulted
  ansible_become_password as workaround.
- `systemctl start` on a Type=oneshot blocks until completion — use
  `--no-block` for long oneshots, then poll status.
