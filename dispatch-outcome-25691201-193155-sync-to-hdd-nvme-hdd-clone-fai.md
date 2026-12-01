# Dispatch outcome — sync-to-hdd NVMe→HDD clone retarget (OPS-1587)

Card: `sync-to-hdd-nvme-hdd-clone-fails-daily-t-95f176` (attempt 2/2)
Host: tony-dell · Branch: `dispatch/25691201-193155-sync-to-hdd-nvme-hdd-clone-fai` · Commit: `4ec79d1bbaf`

## What was found

- Attempt 1 (con01, SIGTERMed by stagnation gate) had already deployed the
  retarget **live** — sdb1 UUID `88d73722-7d55-4c22-bce8-18dad157caa5`
  mounted at `/mnt/hdd-root`, rsync into `/dell-backup/nvme-root-clone/`
  subdir, stray `multi-user.target.wants` symlink deleted — but its repo
  changes never merged (merge-sweep: "no served checkout"). Repo copies
  still carried dead UUID `565f7f54` and rsync'd onto the filesystem
  root, which would have wiped the restic repos at `/dell-backup` root.
- Today's 19:03 run proved the retarget works (31min seed, 150G cloned)
  but exited rsync **code 24** — vanished source files (Chrome cache
  churn) — so the unit reported `failed` despite successful transfer.
- `sync-to-hdd.service` was `enabled` via a stray wants symlink (runs at
  boot AND timer); the unit has no `[Install]` so `systemctl disable`
  couldn't drop it — the playbook now codifies `enabled: false`.
- Timer is **weekly** (`OnCalendar=weekly`, Persistent), not daily as the
  card brief said; next scheduled run Mon 2026-12-07 00:00.
- sdb is a USB external HDD (Innostor enclosure, HGST 1TB).

## What changed (commit 4ec79d1bbaf)

- `ansible/files/tony-dell/local-bin/nvme-hdd-clone.sh` — ported
  attempt-1 live version into repo + added rsync exit-24 tolerance
  (other codes still fail).
- `ansible/files/tony-dell/units/sync-to-hdd.service` — description
  updated to the sdb1 target.
- `ansible/playbooks/tony-dell-base.yml` — `sync-to-hdd.service:
  true→false` in `dell_unit_enable`; KNOWN LIVE ISSUE comment replaced
  with resolution note.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — `rollback:` block
  rewritten (sda5 destroyed 2026-11-18; current sda =
  rescue-efi/rescue-root/timeshift); stale `known_failed` entry for
  sync-to-hdd.service removed after green verification.
- `docs/ssot/infrastructure/tony-dell-drain-plan.md` — decision item 3
  amended.
- `docs/ssot/jobs/ops/2026-12-01-sync-to-hdd-clone-retarget.yml` — job
  record (decision, verification, followups).

## Deployed + verified live

- `ansible-playbook playbooks/tony-dell-base.yml --limit tony-dell
  -e tony_dell_base_apply=true` → changed=2 (script + service disable),
  failed=0; DRIFT-AUDIT `drift=no in sync`. Deployed files byte-identical
  to repo.
- `systemctl is-enabled`: service=`static`, timer=`enabled`.
- `systemctl start --no-block sync-to-hdd.service` → **Finished
  successfully** 19:49:41 +07, Result=success, ExecMainStatus=0,
  5min 28s wall (incremental). rsync exited 0; `/mnt/hdd-root` unmounted
  cleanly; `/dell-backup/nvme-root-clone/` holds a proper rootfs tree.
- Restic repos at `/dell-backup` root (`restic/`, `restic-fleet/`,
  `models/`) untouched — clone is confined to its subdir.

## How to verify

```
systemctl status sync-to-hdd.service sync-to-hdd.timer
journalctl -u sync-to-hdd.service --since today
ls /dell-backup/nvme-root-clone/    # rootfs tree
ansible-playbook -i inventory/hosts.yml playbooks/tony-dell-base.yml \
  --limit tony-dell                  # from ansible/ — expect drift=no
```

## Notes / followups

- Next real timer fire: Mon 2026-12-07 00:00 (weekly). If it fails then,
  check whether the USB HDD enclosure was unplugged.
- The clone is a restore image, not bootable (`/etc/fstab` excluded) —
  matches the drain-plan amendment.

lessons:
- `systemctl is-active --quiet` exits non-zero for `activating` — polling loops for Type=oneshot units must check `systemctl show -p ActiveState` values instead.
- rsync exit 24 (vanished source files) is routine on a live rootfs; backup scripts must tolerate it explicitly or the unit reports failed despite a good transfer.
- A dispatch attempt that deploys live then gets SIGTERMed before merge leaves repo/live drift — on retry, diff live vs repo first; attempt-1's work survived only on the host.
- For a unit with no `[Install]`, codify `enabled: false` in ansible — `systemctl disable` still drops stray `.wants` symlinks that `enable` could never remove.
- `/dell-backup` fs root hosts the restic repos — any rsync `--delete` job onto that disk must target a dedicated subdirectory, never the mount root.
