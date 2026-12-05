#!/usr/bin/env bash
# restart-with-health.sh — weekly litellm.service restart for glibc
# heap/swap hygiene. Card litellm-weekly-restart-cadence-to-reset-97c28b
# (MEM-1785); finding from litellm-working-set-dig 2026-12-05.
#
# CPython never calls malloc_trim: the ~4.2G [heap] VMA ratchets to peak
# demand and the kernel parks the cold tail in swap (~3.8G, ~86%, verified
# dormant — anon refaults ~0). The idc03-memory-guard caps
# (MemoryHigh=1200M/MemoryMax=1600M/MemorySwapMax=3072M) contain RSS but
# cannot shrink dormant swap — only a restart or swapoff/swapon releases it.
#
# Runs from litellm-restart.timer (Sun 06:30 Asia/Bangkok on idc03 — after
# the Sun 05:00 mddb-restart window, clear of the Mon-Sat 05:55 scenario
# bench chain, ~40min before litellm-ledger which reads litellm-db directly
# and is unaffected). litellm.service is a podman quadlet USER unit; the
# restart goes through the user manager, same as scripts/mddb/restart-
# with-health.sh. Health-gates on the container's own liveliness endpoint
# so a wedged restart fails the oneshot instead of silently leaving the
# gateway down.
set -euo pipefail
systemctl --user restart litellm.service
for i in $(seq 1 40); do
  if curl -fsS --max-time 5 "http://100.102.134.91:4000/health/liveliness" >/dev/null 2>&1; then
    echo litellm-restart-ok
    exit 0
  fi
  sleep 3
done
echo "litellm health failed after restart" >&2
exit 1
