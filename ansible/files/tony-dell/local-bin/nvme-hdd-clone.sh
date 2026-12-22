#!/bin/bash
# Clone NVMe root (/) to the dell-backup HDD (UUID 88d73722-…; currently
# sdc1 — sdX names shift with USB port order, always mount by UUID).
# Target is a dedicated SUBDIRECTORY: /dell-backup also holds the restic
# repos (restic/, restic-fleet/, models/) at its filesystem root, so the
# clone must never rsync onto the fs root — --delete would wipe them.
# History: original target was sda5 (pre-migration rollback root,
# UUID 565f7f54...) which was destroyed by the 2026-11-18 sda repartition
# into rescue-efi/rescue-root/timeshift. sda2 rescue-root (79G) is a live
# minimal rescue OS AND too small for the ~156G-used rootfs, so the
# 931G dell-backup USB HDD is the only viable target. The clone is a restore
# IMAGE, not a bootable partition — /etc/fstab stays excluded.
# kk-music-mount is a user rclone FUSE mount (gdrive:KK-Music): root rsync
# gets EACCES stat()ing it -> rc=23 daily failure (seen 2026-12-21); it is
# streamable media, not clone material, so it is excluded like GoogleDrive.
M=/mnt/hdd-root
D=$M/nvme-root-clone
mkdir -p "$M"
mountpoint -q "$M" || mount -o rw UUID=88d73722-7d55-4c22-bce8-18dad157caa5 "$M"
mountpoint -q "$M" || exit 1
# Never rsync onto the wrong filesystem: verify the mount is really the
# dell-backup UUID.
findmnt -n -o UUID --mountpoint "$M" | grep -qx 88d73722-7d55-4c22-bce8-18dad157caa5 || exit 1
mkdir -p "$D"
rsync -aAXHx --delete \
  --exclude=/swapfile --exclude=/boot/efi --exclude=/etc/fstab \
  --exclude=/home/tony/.cache --exclude=/home/tony/GoogleDrive \
  --exclude=/home/tony/kk-music-mount --exclude=$M \
  / "$D"/
rc=$?
# rsync 24 = "some files vanished before they could be transferred" —
# routine on a live rootfs (browser caches churn mid-scan). Everything
# that could be read was transferred; treat as success or the unit
# reports failed on every run. Other codes still fail.
if [ "$rc" -eq 24 ]; then
  echo "nvme-hdd-clone: rsync exited 24 (vanished source files) — accepting"
  rc=0
fi
umount "$M"
exit $rc
