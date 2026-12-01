#!/bin/bash
M=/mnt/hdd-root
mkdir -p $M
mountpoint -q $M || mount -o rw UUID=565f7f54-9eec-47ba-8ea3-fd44a98cba78 $M
mountpoint -q $M || exit 1
rsync -aAXHx --delete \
  --exclude=/swapfile --exclude=/boot/efi --exclude=/etc/fstab \
  --exclude=/home/tony/.cache --exclude=/home/tony/GoogleDrive --exclude=$M \
  / $M/
umount $M
