#!/usr/bin/env bash
# findings-sync — ship info-find session caches to the shared findings store.
#
# Card OPS-1843 phase C. Every Devin/info-find session writes
# ~/.cache/devin/info-find/<project>/sessions/<id>/{audit.ndjson,<sha>.json}
# on the host that ran it — ephemeral, per-host, invisible to other
# sessions. This syncs them to gdrive:search-index/findings/<host>/…
# (structure preserved) so any host/agent can recall how past finds
# resolved. rclone copy is incremental (size+modtime) — safe to run often.
#
# Usage:
#   findings-sync.sh            # sync this host's cache
#   findings-sync.sh --gc-days 90   # also delete LOCAL session dirs older
#                                   # than N days (remote copy is kept —
#                                   # findings are durable by design)
#
# ssot.jobs.yml findings-sync (tony_dell + macbook) runs this daily.
set -euo pipefail

HOST="$(hostname -s | tr '[:upper:]' '[:lower:]')"
SRC="${FANOUT_CACHE:-$HOME/.cache/devin/info-find}"
DST="gdrive:search-index/findings/${HOST}"
GC_DAYS=""

while [ $# -gt 0 ]; do
  case "$1" in
    --gc-days) GC_DAYS="${2:-}"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [ ! -d "$SRC" ]; then
  echo "findings-sync: no cache dir $SRC — nothing to sync"
  exit 0
fi

# audit.ndjson (query plan + result verdicts) and the per-session plan
# cache JSONs. --include is OR'd; everything else under the cache root
# (locks, tmp) stays local.
rclone copy "$SRC" "$DST" \
  --include "**/sessions/*/audit.ndjson" \
  --include "**/sessions/*/*.json" \
  --transfers 8 --checkers 8 --stats-one-line --stats 15s

echo "findings-sync: $SRC -> $DST"

if [ -n "$GC_DAYS" ]; then
  # Local TTL only — gdrive keeps the durable copy. Session dirs hold
  # only regenerable cache + the audit trail now preserved remotely.
  find "$SRC" -type d -path "*/sessions/*" -mtime "+${GC_DAYS}" -prune \
    -exec rm -rf {} + 2>/dev/null || true
  echo "findings-sync: GC'd local session dirs older than ${GC_DAYS}d"
fi
