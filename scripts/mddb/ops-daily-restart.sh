#!/usr/bin/env bash
# mddb-ops daily restart — bounds bbolt freelist growth + RSS/GC thrash on the
# ops bank (MEM-1701, decision a+c 2026-12-04). The ops DB regrows write
# stalls within ~24h of a restart under host-logs/telemetry write load; the
# weekly mddb-restart.timer only covers all banks Sundays 05:00, so ops gets
# a daily scoped restart at 04:30. Same backup-running guard as
# ~/.local/bin/mddb-restart-with-health.sh. Health-gated on :11026.
set -euo pipefail
# 2026-12-09 (card mddb-backup-service-starved-by-90min-cap): is-active exits
# non-zero for "activating" — and a Type=oneshot is "activating" for its whole
# run — so the old >/dev/null check never fired and this restart SIGTERMed
# mddb-ops mid-pull at 04:31. Match the state text instead.
for unit in mddb-backup.service prune-old-docs.service device-telemetry-prune.service; do
  case "$(systemctl --user is-active "$unit" 2>/dev/null || true)" in
    active|activating|reloading) echo "${unit}-running"; exit 0 ;;
  esac
done
# 2026-12-24 (MEM-2967): skip while compaction maintenance flag is active (<6h)
# or a standalone prune/drain process is running.
maint_flag="/home/tony/.local/state/mddb-ops-maintenance/active"
if [ -f "$maint_flag" ] && [ -n "$(find "$maint_flag" -mmin -360 2>/dev/null)" ]; then
  echo maintenance-flag-active; exit 0
fi
if pgrep -f 'prune-old-docs\.py|host-logs-drain\.py' >/dev/null 2>&1; then
  echo standalone-prune-running; exit 0
fi
systemctl --user restart mddb-ops.service
ok=0
for i in $(seq 1 20); do
  if curl -fsS --max-time 5 "http://100.102.134.91:11026/health" >/dev/null 2>&1; then
    ok=1
    break
  fi
  sleep 3
done
[ "$ok" = 1 ] || { echo "health failed on :11026" >&2; exit 1; }
echo mddb-ops-restart-ok
