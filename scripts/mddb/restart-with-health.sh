#!/usr/bin/env bash
set -euo pipefail
# 2026-12-09: is-active exits non-zero on "activating" (the whole run for a
# oneshot) — match state text so a running backup actually defers restart.
case "$(systemctl --user is-active mddb-backup.service 2>/dev/null || true)" in
  active|activating|reloading) echo backup-running; exit 0 ;;
esac
systemctl --user restart mddb.service mddb-ops.service mddb-cms.service mddb-panel.service
for p in 11023 11026 11027; do
  ok=0
  for i in $(seq 1 15); do
    if curl -fsS --max-time 5 "http://100.102.134.91:${p}/health" >/dev/null 2>&1; then
      ok=1
      break
    fi
    sleep 3
  done
  [ "$ok" = 1 ] || { echo "health failed on port $p" >&2; exit 1; }
done
echo mddb-restart-ok
