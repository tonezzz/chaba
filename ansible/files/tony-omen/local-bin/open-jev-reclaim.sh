#!/bin/bash
# Managed by chaba/ansible (open-jev-guard.yml). Do not edit on host.
# Restart open-jev only when its cgroup swap exceeds the threshold.
set -u
unit=open-jev.service
threshold_mb=4096
raw=$(systemctl --user show "$unit" -p MemorySwapCurrent --value 2>/dev/null || echo 0)
case "$raw" in
  ''|'[not set]') raw=0 ;;
esac
swap_mb=$((raw / 1048576))
if [ "$swap_mb" -gt "$threshold_mb" ]; then
  echo "open-jev swap ${swap_mb}MiB > ${threshold_mb}MiB - restarting $unit"
  systemctl --user restart "$unit"
else
  echo "open-jev swap ${swap_mb}MiB <= ${threshold_mb}MiB - no restart needed"
fi
