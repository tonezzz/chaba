#!/usr/bin/env bash
# data-durability-sync.sh — pull-based nightly replica of single-copy,
# gitignored datasets to a second host (card ops-data-durability-rsync,
# evidence OPS-1731/lab-data-asset-catalog).
#
# Runs ON the replica host (mn01). Pulls declared source dirs from
# fleet hosts over ssh+rsync (tailnet). ADDITIVE ONLY — no --delete:
# a durability copy must survive upstream deletions/accidents; the
# replica is a second copy, not a mirror. None of the legs are pure
# caches, so --delete is never used (card spec: delete only for
# pure-cache dirs — there are none here).
#
# Dest layout: $DEST_ROOT/<src_host>/<path-relative-to-remote-home>/
#   e.g. tony-dell:~/gold-eval/ -> ~/data-durability/tony-dell/gold-eval/
# Restore = reverse pull, see card close comment / runbook
# docs/ssot/jobs/ops/2026-12-19-data-durability-rsync.yml.
#
# Usage:
#   data-durability-sync.sh              # full sync (locked)
#   data-durability-sync.sh --dry-run    # itemize what WOULD transfer
#   data-durability-sync.sh gold-eval    # only legs matching substring
#
# Env (DATA_DURABILITY_* prefix):
#   DATA_DURABILITY_ROOT        default ~/data-durability
#   DATA_DURABILITY_MIN_FREE_GB default 20 (dest fs free floor)
#   DATA_DURABILITY_BOARD_API   default https://idc03.taila0626a.ts.net:10000
set -uo pipefail

ROOT="${DATA_DURABILITY_ROOT:-$HOME/data-durability}"
MIN_FREE_GB="${DATA_DURABILITY_MIN_FREE_GB:-20}"
BOARD_API="${DATA_DURABILITY_BOARD_API:-https://idc03.taila0626a.ts.net:10000}"
LOCK=/tmp/data-durability-sync.lock
STATUS="$ROOT/status.json"
DRY=0
LEG_FILTER=""
for a in "$@"; do
  case "$a" in
    --dry-run|-n) DRY=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) LEG_FILTER="$a" ;;
  esac
done

log() { echo "[$(date '+%F %T')] $*"; }

alert() {
  local msg="data-durability-sync mn01 $(date '+%F %T'): $*"
  log "ALERT: $msg"
  BOARD_API="$BOARD_API" ALERT_MSG="$msg" python3 - <<'PY' || true
import json, os, urllib.request
api, msg = os.environ["BOARD_API"], os.environ["ALERT_MSG"]
body = {"text": msg, "label": "data-durability-sync failure on mn01",
        "priority": "medium", "tags": ["ops", "backup", "durability"]}
try:
    req = urllib.request.Request(api + "/inbox",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()
except Exception as e:
    print(f"board-api /inbox failed: {e}", file=__import__("sys").stderr)
PY
}

# ---- leg table: host|src-rel-to-remote-home|note -------------------------
# src paths are relative to the remote user's $HOME; trailing slash =
# copy dir CONTENTS into the matching dest dir.
LEGS=(
  # --- tony-dell ---
  "tony-dell|gold-eval/|YLG book + watch/paper/forecast/imports state (confidential)"
  "tony-dell|bank-harvest/|KAsset+cash ledgers, txns.db/pdf-index.db (confidential)"
  "tony-dell|set-eval/|SET strategy eval state + shadow alerts"
  "tony-dell|CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/|gold-thb-usd panels + SET50 factsheets ~1.4G (fetch_set_archive/us_prices/GDELT)"
  # --- idc03 (served checkout chaba-tony-dell) ---
  "idc03|CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/data/|SET archive + us_prices + news_candidates pool (GDELT backfill hours)"
  "idc03|CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/catalog/|event/FDI/news catalog JSONL"
  "idc03|CascadeProjects/chaba-tony-dell/data/|served-checkout data dirs (vi-*, etoro, digests)"
)

# Global deny-list — secrets must never leave the source host. Applied
# to every leg; over-matching a stray filename is acceptable, leaking a
# secret is not.
EXCLUDES=(
  --exclude='.git/'
  --exclude='__pycache__/'
  --exclude='*.pyc'
  --exclude='.DS_Store'
  --exclude='Thumbs.db'
  --exclude='.env'
  --exclude='.env.*'
  --exclude='*.env'
  --exclude='*secret*'
  --exclude='*credential*'
  --exclude='*.pem'
  --exclude='*.key'
  --exclude='id_rsa*'
  --exclude='id_ed25519*'
  --exclude='.rsync-partial/'
)

SSH="ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=6"

exec 9>"$LOCK"
flock -n 9 || { log "another sync is running — exit"; exit 0; }

mkdir -p "$ROOT"

# ---- dest headroom guard (once — all legs share one filesystem) ---------
free_kb=$(df -kP "$ROOT" | awk 'NR==2 {print $4}')
need_kb=$((MIN_FREE_GB * 1024 * 1024))
if [ "${free_kb:-0}" -lt "$need_kb" ]; then
  alert "SKIP — dest headroom: $((free_kb/1024/1024))G free < ${MIN_FREE_GB}G on $(hostname)"
  exit 1
fi
log "dest $ROOT free $((free_kb/1024/1024))G (floor ${MIN_FREE_GB}G)"

# ---- sync legs ------------------------------------------------------------
declare -a RESULTS=()
fail=0
ran=0
for leg in "${LEGS[@]}"; do
  host="${leg%%|*}"; rest="${leg#*|}"
  src="${rest%%|*}"; note="${rest#*|}"
  [ -n "$LEG_FILTER" ] && [[ "$leg" != *"$LEG_FILTER"* ]] && continue
  ran=$((ran + 1))
  dest="$ROOT/$host/${src%/}"
  mkdir -p "$dest"
  log "leg $ran: $host:~/$src -> $dest  ($note)"

  rsync_args=(-az --timeout=300 --partial --partial-dir=.rsync-partial
              -e "$SSH" "${EXCLUDES[@]}")
  [ "$DRY" = 1 ] && rsync_args+=(-n --itemize-changes --stats)
  rsync_args+=("${host}:~/${src}" "$dest/")

  if rsync "${rsync_args[@]}"; then
    rc=0
  else
    rc=$?
    fail=$((fail + 1))
    log "leg FAILED rc=$rc: $host:~/$src"
    [ "$DRY" = 1 ] || alert "rsync leg failed rc=$rc: $host:~/$src ($note)"
  fi
  RESULTS+=("{\"src\":\"$host:~/$src\",\"dest\":\"$dest\",\"rc\":$rc}")
done

if [ "$ran" -eq 0 ]; then
  log "no legs matched filter '$LEG_FILTER'"
  exit 2
fi

# ---- status file (consumer surface: 'is the replica fresh?') -------------
bytes=$(du -sb "$ROOT" 2>/dev/null | cut -f1)
[ "$fail" -eq 0 ] && ok=1 || ok=0
legs_json=$(printf '%s,' "${RESULTS[@]}"); legs_json="[${legs_json%,}]"
STATUS_LEGS="$legs_json" STATUS_OK="$ok" STATUS_FAIL="$fail" \
STATUS_RAN="$ran" STATUS_DRY="$DRY" STATUS_BYTES="${bytes:-0}" \
STATUS_ROOT="$ROOT" \
python3 - "$STATUS" <<'PY'
import json, os, sys, datetime
status = {
  "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
  "host": os.uname().nodename,
  "dest_root": os.environ["STATUS_ROOT"],
  "ok": os.environ["STATUS_OK"] == "1",
  "legs_failed": int(os.environ["STATUS_FAIL"]),
  "legs_run": int(os.environ["STATUS_RAN"]),
  "dry_run": os.environ["STATUS_DRY"] == "1",
  "dest_bytes": int(os.environ["STATUS_BYTES"]),
  "legs": json.loads(os.environ["STATUS_LEGS"]),
}
open(sys.argv[1], "w").write(json.dumps(status, indent=2) + "\n")
PY

if [ "$DRY" = 1 ]; then
  log "dry-run complete — $ran legs itemized above, nothing transferred"
  exit 0
fi

if [ "$fail" -gt 0 ]; then
  alert "done with $fail/$ran leg(s) FAILED — see journal; successful legs still landed (additive)"
  exit 1
fi
log "done — $ran legs synced -> $ROOT ($((bytes/1024/1024)) MiB total)"
