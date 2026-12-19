#!/usr/bin/env bash
# chaba-data-sync.sh — populate the shared read-only data tier that
# dispatch worktrees consume (card ops-shared-data-tier; evidence: the
# recurring 'worktrees lack experiments/*/data' primer tax — every
# data-touching dispatch used to ssh-copy or rebuild the same
# gitignored panels).
#
# Runs ON each job host (tony-dell, idc03, idc02, con01, mn01,
# tony-omen). Pulls declared dataset legs from their CANONICAL host
# over ssh+rsync (tailnet) into:
#
#   ~/CascadeProjects/chaba-data/<dataset>/...
#
# which dispatch sessions see as $DATA_DIR (devin-dispatch /
# claude-dispatch export it when the dir exists; contract documented
# in docs/kb/shared-data-tier.md and the dispatch_task DATA_TIER
# block). READ-ONLY for consumers — this script is the ONLY writer.
#
# MIRROR semantics (--delete): the tier is a consumption cache, not a
# backup — canonical hosts stay authoritative and OPS-1737's
# data-durability-sync (mn01 ~/data-durability/, additive) owns
# disaster recovery. --delete keeps the tier faithful and self-cleans
# stray writes; --delete-excluded is NEVER used so excluded paths are
# untouched.
#
# Canonical sources (verified via OPS-1731 data-assets.yml 2026-12-19):
#   idc03  served checkout ~/CascadeProjects/chaba-tony-dell/
#          experiments/fdi-sector-impact/{data,catalog}
#          (set_stocks panels, us_prices, news_candidates.jsonl pool,
#          seen-state, study outputs — ~35M)
#   tony-dell exec checkout ~/CascadeProjects/chaba/
#          experiments/gold-thb-usd-causality/data
#          (xau_usd/usd_thb/mai/set*_stocks*/set_pit_stocks*/
#          set-foreign-trade/jump_hazard — ~390M; set50_factsheets/
#          ~1.1G document store EXCLUDED — pull live if a fundamentals
#          study needs it)
#
# When this host IS the canonical host for a leg (hostname match), the
# leg rsyncs from the local filesystem — no ssh loop.
#
# Usage:
#   chaba-data-sync.sh              # full sync (locked)
#   chaba-data-sync.sh --dry-run    # itemize what WOULD transfer
#   chaba-data-sync.sh gold-lab     # only legs matching substring
#
# Env (CHABA_DATA_* prefix):
#   CHABA_DATA_ROOT        default ~/CascadeProjects/chaba-data
#   CHABA_DATA_MIN_FREE_MB per-leg floor override is built into the leg
#                          table; this env raises the GLOBAL floor
#                          (default 256 MB — each leg also carries its
#                          own expected-size floor)
#   CHABA_DATA_BOARD_API   default https://idc03.taila0626a.ts.net:10000
#   CHABA_DATA_FORCE       =1 disables the df pre-flight (debug only)
set -uo pipefail

ROOT="${CHABA_DATA_ROOT:-$HOME/CascadeProjects/chaba-data}"
GLOBAL_MIN_FREE_MB="${CHABA_DATA_MIN_FREE_MB:-256}"
BOARD_API="${CHABA_DATA_BOARD_API:-https://idc03.taila0626a.ts.net:10000}"
LOCK=/tmp/chaba-data-sync.lock
STATUS="$ROOT/status.json"
DRY=0
LEG_FILTER=""
for a in "$@"; do
  case "$a" in
    --dry-run|-n) DRY=1 ;;
    -h|--help) sed -n '2,40p' "$0"; exit 0 ;;
    *) LEG_FILTER="$a" ;;
  esac
done

log() { echo "[$(date '+%F %T')] $*"; }

alert() {
  local msg="chaba-data-sync $(hostname) $(date '+%F %T'): $*"
  log "ALERT: $msg"
  BOARD_API="$BOARD_API" ALERT_MSG="$msg" python3 - <<'PY' || true
import json, os, urllib.request
api, msg = os.environ["BOARD_API"], os.environ["ALERT_MSG"]
body = {"text": msg, "label": "chaba-data-sync failure",
        "priority": "medium", "tags": ["ops", "data-tier"]}
try:
    req = urllib.request.Request(api + "/inbox",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()
except Exception as e:
    print(f"board-api /inbox failed: {e}", file=__import__("sys").stderr)
PY
}

# ---- leg table -------------------------------------------------------------
# name|canonical_host|src-rel-to-that-host's-home|dest-rel-under-ROOT|
#   min-free-MB-on-dest|note
# canonical_host is an ssh alias AND the remote hostname; when it equals
# this host's `hostname` the leg syncs locally (no ssh).
LEGS=(
  "fdi-data|idc03|CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/data|fdi-sector-impact/data|512|SET archive set_stocks/+us_prices/, news_candidates.jsonl pool, seen-state, study outputs ~35M"
  "fdi-catalog|idc03|CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/catalog|fdi-sector-impact/catalog|128|promoted event catalog events_*/news_events_*/macro_events ~96K"
  "gold-lab|tony-dell|CascadeProjects/chaba/experiments/gold-thb-usd-causality/data|gold-thb-usd-causality/data|2048|xau_usd/usd_thb/mai/set*_stocks*/set_pit_stocks*/set-foreign-trade/jump_hazard panels ~390M (set50_factsheets excluded)"
)

# Per-leg rsync excludes appended to the global deny-list. The gold-lab
# leg drops the 1.1G set50_factsheets document store (filings PDFs,
# raw/, panels binaries) — dispatch studies consume the CSV panels; a
# fundamentals dispatch pulls that subtree live from tony-dell. The
# exclude is anchored to the transfer root and never reaches the dest.
LEG_EXCLUDES=(
  "gold-lab|--exclude=/set50_factsheets/"
)

# Global deny-list — secrets must never enter the tier (same posture as
# OPS-1737's data-durability-sync; over-matching a stray filename is
# acceptable, leaking a secret is not).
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
SELF="$(hostname)"

exec 9>"$LOCK"
flock -n 9 || { log "another sync is running — exit"; exit 0; }

mkdir -p "$ROOT"

free_mb() { df -Pm "$ROOT" | awk 'NR==2 {print $4}'; }

# ---- sync legs ---------------------------------------------------------------
declare -a RESULTS=()
fail=0
skipped=0
ran=0
for leg in "${LEGS[@]}"; do
  IFS='|' read -r name canon src dest_rel minfree note <<<"$leg"
  [ -n "$LEG_FILTER" ] && [[ "$leg" != *"$LEG_FILTER"* ]] && continue
  ran=$((ran + 1))
  dest="$ROOT/$dest_rel"
  mkdir -p "$dest"

  # ---- df pre-flight (OPS-1737 actuator contract): skip legs that
  # don't fit; the tier degrades per-dataset, never half-fills a disk.
  fb=$(free_mb)
  need=$(( minfree > GLOBAL_MIN_FREE_MB ? minfree : GLOBAL_MIN_FREE_MB ))
  if [ "${CHABA_DATA_FORCE:-0}" != "1" ] && [ "${fb:-0}" -lt "$need" ]; then
    log "SKIP $name — dest headroom: ${fb}M free < ${need}M floor on $(hostname)"
    skipped=$((skipped + 1))
    RESULTS+=("{\"name\":\"$name\",\"dest\":\"$dest\",\"rc\":-3,\"skipped\":\"headroom ${fb}M < ${need}M\"}")
    continue
  fi

  # ---- per-leg extra excludes (gold-lab drops set50_factsheets/)
  leg_ex=()
  for le in "${LEG_EXCLUDES[@]}"; do
    [[ "$le" == "$name|"* ]] && leg_ex+=("${le#*|}")
  done

  rsync_args=(-az --timeout=300 --partial --partial-dir=.rsync-partial
              --delete --delete-delay --exclude='*.tmp'
              -e "$SSH" "${EXCLUDES[@]}" "${leg_ex[@]}")
  [ "$DRY" = 1 ] && rsync_args+=(-n --itemize-changes --stats)

  if [ "$canon" = "$SELF" ]; then
    # Canonical host == this host: local mirror, no ssh hop.
    src_path="$HOME/$src"
    [ -d "$src_path" ] || {
      log "leg $name: LOCAL source missing $src_path — FAIL"
      fail=$((fail + 1))
      RESULTS+=("{\"name\":\"$name\",\"dest\":\"$dest\",\"rc\":-4}")
      continue
    }
    log "leg $name: local $src_path -> $dest  ($note)"
    rsync_args+=("$src_path/" "$dest/")
  else
    log "leg $name: $canon:~/$src -> $dest  ($note)"
    rsync_args+=("${canon}:~/${src}/" "$dest/")
  fi

  if rsync "${rsync_args[@]}"; then
    rc=0
  else
    rc=$?
    fail=$((fail + 1))
    log "leg FAILED rc=$rc: $name ($canon:~/$src)"
    [ "$DRY" = 1 ] || alert "rsync leg failed rc=$rc: $name ($canon:~/$src)"
  fi
  RESULTS+=("{\"name\":\"$name\",\"src\":\"$canon:~/$src\",\"dest\":\"$dest\",\"rc\":$rc}")
done

if [ "$ran" -eq 0 ]; then
  log "no legs matched filter '$LEG_FILTER'"
  exit 2
fi

# ---- status file (consumer/monitoring surface: 'is the tier fresh?') ------
bytes=$(du -sb "$ROOT" 2>/dev/null | cut -f1)
[ "$fail" -eq 0 ] && ok=1 || ok=0
legs_json=$(printf '%s,' "${RESULTS[@]}"); legs_json="[${legs_json%,}]"
STATUS_LEGS="$legs_json" STATUS_OK="$ok" STATUS_FAIL="$fail" \
STATUS_SKIP="$skipped" STATUS_RAN="$ran" STATUS_DRY="$DRY" \
STATUS_BYTES="${bytes:-0}" STATUS_ROOT="$ROOT" STATUS_HOST="$(hostname)" \
python3 - "$STATUS" <<'PY'
import json, os, sys, datetime
status = {
  "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
  "host": os.environ["STATUS_HOST"],
  "dest_root": os.environ["STATUS_ROOT"],
  "ok": os.environ["STATUS_OK"] == "1",
  "legs_failed": int(os.environ["STATUS_FAIL"]),
  "legs_skipped_headroom": int(os.environ["STATUS_SKIP"]),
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
  alert "done with $fail/$ran leg(s) FAILED — see journal; successful legs still landed"
  exit 1
fi
log "done — $ran legs ($skipped skipped on headroom) -> $ROOT ($((bytes/1024/1024)) MiB total)"
