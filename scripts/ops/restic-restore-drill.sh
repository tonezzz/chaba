#!/usr/bin/env bash
# restic-restore-drill.sh — quarterly restore drill for the tony-dell
# /dell-backup restic repos (card gdrive-dr-backup-tier, OPS-2078
# verifies-by-surface pattern: prove the backup by restoring it, not by
# trusting the producer).
#
# What it does (runs on tony-dell via the restic-restore-drill.timer,
# quarterly — see ssot.jobs.yml):
#   1. enumerate candidate repos (/dell-backup/restic +
#      /dell-backup/restic-fleet/* + /dell-backup/restic-fleet-gdrive-
#      mirror/* + the remote hosts' rclone:gdrive:chaba-restic/*
#      primaries — split-by-geography, card gdrive-dr-backup-tier),
#      read each repo's latest snapshot id+size via
#      `restic snapshots --latest 1 --json` (passwords from the same
#      ~/.config/secrets/restic-*.env convention as
#      restic-gdrive-mirror.sh — values never printed)
#   2. pick the SMALLEST latest snapshot that fits the tmpfs target
#      (default /dev/shm — RAM-backed, so a drill never touches disk)
#   3. `restic restore <id> --target <tmpfs>` — full decrypt+write
#   4. checksum-verify N sampled files two ways: sha256 of the restored
#      file vs sha256 of `restic dump <id> <path>` — proves the whole
#      chain (repo read -> decrypt -> restore) end to end
#   5. post the verdict to card comms via board-api (/comment), then
#      wipe the tmpfs target
#
# Env (optional):
#   RESTIC_DRILL_REPOS        space-separated repo paths (default: auto)
#   RESTIC_DRILL_GDRIVE_REPOS space-separated rclone: repo URLs added
#                             as candidates (default: the 3 remote
#                             hosts' gdrive primaries — the DR path)
#   RESTIC_DRILL_TARGET       default /dev/shm/restic-drill
#   RESTIC_DRILL_FILES        files to checksum-verify (default 25)
#   RESTIC_DRILL_CARD         board card id for the comms post
#                             (default gdrive-dr-backup-tier)
#   RESTIC_DRILL_BOARD_API    default https://idc03.taila0626a.ts.net:10000
#   RESTIC_DRILL_ONLY_REPO    force a specific repo path (skip sizing)
#
# Exit 0 = drill passed (or was cleanly skipped — no candidates);
# exit 1 = drill FAILED (posted to card comms as FAIL).
set -uo pipefail
# restic's rclone: backend execs `rclone` by name — keep ~/.local/bin on
# PATH even under a bare systemd user unit.
export PATH="$HOME/.local/bin:$PATH"

HOME_DIR="$HOME"
SECRETS_DIR="$HOME_DIR/.config/secrets"
LOG="$HOME_DIR/var/log/restic-restore-drill.log"
LOCK=/tmp/restic-restore-drill.lock
mkdir -p "$HOME_DIR/var/log"
exec >>"$LOG" 2>&1

echo "=== $(date -Is) restic-restore-drill start ==="

RESTIC="${RESTIC_DRILL_RESTIC:-$(command -v restic 2>/dev/null || true)}"
[ -n "$RESTIC" ] || RESTIC="$HOME_DIR/.local/bin/restic"
TARGET="${RESTIC_DRILL_TARGET:-/dev/shm/restic-drill}"
NFILES="${RESTIC_DRILL_FILES:-25}"
CARD="${RESTIC_DRILL_CARD:-gdrive-dr-backup-tier}"
BOARD_API="${RESTIC_DRILL_BOARD_API:-https://idc03.taila0626a.ts.net:10000}"
ONLY_REPO="${RESTIC_DRILL_ONLY_REPO:-}"

# never rm -rf anything outside the tmpfs drill dir
case "$TARGET" in
  /dev/shm/*|/tmp/*|/run/user/*/restic-drill*) ;;
  *) echo "REFUSING unsafe RESTIC_DRILL_TARGET=$TARGET"; exit 64 ;;
esac
[ -n "$TARGET" ] && [ "$TARGET" != "/" ] || { echo "empty target"; exit 64; }

log() { echo "[$(date '+%F %T')] $*"; }

post_comms() {
  # $1 = PASS|FAIL|SKIP, $2 = detail text
  local verdict="$1" detail="$2"
  BOARD_API="$BOARD_API" CARD_ID="$CARD" VERDICT="$verdict" DETAIL="$detail" python3 - <<'PY' || true
import json, os, urllib.request
from datetime import datetime
api = os.environ["BOARD_API"].rstrip("/")
body = {"id": os.environ["CARD_ID"], "from": "chaba",
        "text": "restic-restore-drill %s %s @%s: %s" % (
            datetime.now().strftime("%Y-%m-%d"),
            os.environ["VERDICT"], os.uname().nodename,
            os.environ["DETAIL"][:1500])}
try:
    req = urllib.request.Request(api + "/comment",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=20).read()
    print("comms posted:", body["text"][:120])
except Exception as e:
    print("board-api comms failed:", e)
PY
}

is_restic_repo_dir() { [ -f "$1/config" ] && [ -d "$1/snapshots" ] && [ -d "$1/data" ]; }

env_for_repo() {
  case "$1" in
    /dell-backup/restic)            echo "restic-dell.env" ;;
    /dell-backup/restic-fleet/*|/dell-backup/restic-fleet-gdrive-mirror/*)
      echo "restic-fleet-${1##*/}.env" ;;
    rclone:gdrive:chaba-restic/*)
      slug="${1##*/}"
      [ "$slug" = "tony-dell" ] && echo "restic-dell.env" \
        || echo "restic-fleet-$slug.env" ;;
    *restic-offsite*)               echo "restic-offsite.env" ;;
    *)                              echo "" ;;
  esac
}

source_repo_env() {
  # $1 = repo path; sources its secrets env into THIS shell when the
  # conventional env file exists (clearing RESTIC_* first so a previous
  # repo's password can never bleed into this repo's auth check).
  # With no env file, ambient RESTIC_PASSWORD* is left alone — an
  # operator can still drill an arbitrary repo by exporting it.
  local envf; envf="$(env_for_repo "$1")"
  if [ -n "$envf" ] && [ -f "$SECRETS_DIR/$envf" ]; then
    unset RESTIC_REPOSITORY RESTIC_REPOSITORY_FILE RESTIC_PASSWORD \
          RESTIC_PASSWORD_FILE RESTIC_FROM_PASSWORD RESTIC_FROM_PASSWORD_FILE
    set -a; . "$SECRETS_DIR/$envf"; set +a
    log "creds: $1 <- $envf"
  else
    log "creds: $1 <- ambient (no $envf)"
  fi
  [ -n "${RESTIC_PASSWORD:-}${RESTIC_PASSWORD_FILE:-}" ]
}

latest_snapshot() {
  # $1 = repo -> "<id>|<total_bytes>" of the largest latest-per-host
  # snapshot (drill restores ONE snapshot — pick the biggest so the
  # tmpfs fit check is conservative), rc!=0 on failure.
  # Snapshots with an empty summary (older restic, restic-copy
  # artifacts) carry no byte counts — fall back to `restic stats
  # --mode restore-size` so they are sized rather than skipped as
  # unreadable.
  local out sid bytes
  out="$("$RESTIC" -r "$1" snapshots --latest 1 --json 2>/dev/null \
    | python3 -c 'import json,sys
try:
    s=json.load(sys.stdin)
    if not s: sys.exit(1)
    def kb(x):
        sm=x.get("summary") or {}
        return sm.get("total_bytes_processed") or sm.get("total_bytes") or 0
    top=max(s, key=lambda x:(kb(x), x.get("time","")))
    print("%s|%s" % (top.get("id",""), kb(top)))
except Exception:
    sys.exit(1)')" || return 1
  sid="${out%%|*}"; bytes="${out#*|}"
  [ -n "$sid" ] || return 1
  if [ "${bytes:-0}" -eq 0 ] 2>/dev/null; then
    bytes="$("$RESTIC" -r "$1" stats --mode restore-size "$sid" 2>/dev/null \
      | python3 -c 'import re,sys
m=re.search(r"Total Size:\s*([0-9.]+)\s*([A-Za-z]+)", sys.stdin.read())
if not m: sys.exit(1)
u={"B":1,"kB":10**3,"KB":10**3,"KiB":2**10,"MiB":2**20,"M":2**20,
   "GiB":2**30,"G":2**30,"TiB":2**40,"T":2**40,"PiB":2**50,"P":2**50,
   "EiB":2**60,"E":2**60}.get(m.group(2))
if u is None: sys.exit(1)
print(int(float(m.group(1))*u))' 2>/dev/null || echo 0)"
  fi
  printf '%s|%s\n' "$sid" "${bytes:-0}"
}

# ---- candidate enumeration -------------------------------------------

CANDIDATES=()
if [ -n "$ONLY_REPO" ]; then
  CANDIDATES=("$ONLY_REPO")
elif [ -n "${RESTIC_DRILL_REPOS:-}" ]; then
  # shellcheck disable=SC2206
  CANDIDATES=(${RESTIC_DRILL_REPOS})
else
  for repo in /dell-backup/restic /dell-backup/restic-fleet/*/ \
              /dell-backup/restic-fleet-gdrive-mirror/*/; do
    repo="${repo%/}"
    is_restic_repo_dir "$repo" || continue
    CANDIDATES+=("$repo")
  done
  # remote hosts' gdrive primaries — the DR path itself; a repo that
  # does not exist yet simply fails the snapshot query and is skipped
  # in the sizing loop
  DRILL_GDRIVE_REPOS="${RESTIC_DRILL_GDRIVE_REPOS:-rclone:gdrive:chaba-restic/idc02 rclone:gdrive:chaba-restic/idc03 rclone:gdrive:chaba-restic/con01}"
  for repo in $DRILL_GDRIVE_REPOS; do
    [ -n "$repo" ] && CANDIDATES+=("$repo")
  done
fi

if [ "${#CANDIDATES[@]}" -eq 0 ]; then
  log "no candidate repos — nothing to drill"
  post_comms SKIP "no restic repos found under /dell-backup (is it mounted?)"
  echo "=== $(date -Is) SKIP ==="
  exit 0
fi

# ---- pick smallest latest snapshot that fits tmpfs --------------------

avail_kb=$(df -k "$(dirname "$TARGET")" 2>/dev/null | awk 'NR==2{print $4}')
[ -n "$avail_kb" ] || avail_kb=$(df -k /dev/shm | awk 'NR==2{print $4}')
avail_bytes=$(( ${avail_kb:-0} * 1024 ))
log "tmpfs target=$TARGET avail=${avail_kb}K"

declare -a SIZED=()
for repo in "${CANDIDATES[@]}"; do
  if ! source_repo_env "$repo"; then
    log "repo $repo: no credentials — skipped"
    continue
  fi
  info="$(latest_snapshot "$repo")" || { log "repo $repo: snapshot query failed"; continue; }
  sid="${info%%|*}"; bytes="${info#*|}"
  [ -n "$sid" ] && [ "$bytes" -gt 0 ] 2>/dev/null || { log "repo $repo: empty snapshot info"; continue; }
  SIZED+=("$bytes|$sid|$repo")
done

if [ "${#SIZED[@]}" -eq 0 ]; then
  log "no repo produced a snapshot — drill impossible"
  post_comms FAIL "all candidate repos unreadable (auth or repo damage?)"
  echo "=== $(date -Is) FAIL: no readable snapshots ==="
  exit 1
fi

IFS=$'\n' SORTED=($(printf '%s\n' "${SIZED[@]}" | sort -n)); unset IFS
CHOSEN=""; CHOSEN_SNAP=""; CHOSEN_BYTES=0
for entry in "${SORTED[@]}"; do
  bytes="${entry%%|*}"; rest="${entry#*|}"
  sid="${rest%%|*}"; repo="${rest#*|}"
  # headroom: restore ~= total_bytes plus fs slack
  if [ "$bytes" -lt $(( avail_bytes * 8 / 10 )) ]; then
    CHOSEN="$repo"; CHOSEN_SNAP="$sid"; CHOSEN_BYTES="$bytes"; break
  fi
  log "repo $repo snapshot ${bytes}B too large for tmpfs (${avail_bytes}B avail) — trying next smallest"
done

if [ -z "$CHOSEN" ]; then
  log "no snapshot fits tmpfs ($avail_bytes B available)"
  post_comms FAIL "smallest snapshot exceeds tmpfs capacity — drill could not run"
  echo "=== $(date -Is) FAIL: tmpfs too small ==="
  exit 1
fi

human=$(numfmt --to=iec "$CHOSEN_BYTES" 2>/dev/null || echo "${CHOSEN_BYTES}B")
log "chosen repo=$CHOSEN snap=${CHOSEN_SNAP:0:8} snapshot=$human"

# ---- restore ----------------------------------------------------------

exec 9>"$LOCK"
flock -n 9 || { log "another drill holds $LOCK — exit"; exit 0; }

# source the chosen repo's credentials once for restore + dump
if ! source_repo_env "$CHOSEN"; then
  post_comms FAIL "lost credentials for chosen repo $CHOSEN mid-run"
  echo "=== $(date -Is) FAIL: creds ==="
  exit 1
fi

rm -rf "$TARGET"
mkdir -p "$TARGET"

restore_rc=0
"$RESTIC" -r "$CHOSEN" restore "$CHOSEN_SNAP" --target "$TARGET" || restore_rc=$?

if [ "$restore_rc" -ne 0 ]; then
  log "restore FAILED rc=$restore_rc"
  post_comms FAIL "restic restore of $CHOSEN@${CHOSEN_SNAP:0:8} failed rc=$restore_rc"
  rm -rf "$TARGET"
  echo "=== $(date -Is) FAIL: restore rc=$restore_rc ==="
  exit 1
fi

# ---- checksum-verify N sampled files ----------------------------------

mapfile -t files < <(find "$TARGET" -type f | shuf -n "$NFILES" | sort)
total_files=$(find "$TARGET" -type f | wc -l)
log "restored $total_files files; verifying ${#files[@]} samples"

if [ "${#files[@]}" -eq 0 ]; then
  log "restore produced zero files — treating as failure"
  post_comms FAIL "$CHOSEN@${CHOSEN_SNAP:0:8} restored 0 files"
  rm -rf "$TARGET"
  echo "=== $(date -Is) FAIL: empty restore ==="
  exit 1
fi

mismatch=0; checked=0; skipped=0
for f in "${files[@]}"; do
  # snapshot path = restored path minus the target prefix
  snap_path="/${f#$TARGET/}"
  local_sum=$(sha256sum "$f" | awk '{print $1}')
  dump_sum=$("$RESTIC" -r "$CHOSEN" dump "$CHOSEN_SNAP" "$snap_path" 2>/dev/null | sha256sum | awk '{print $1}')
  if [ -z "$dump_sum" ]; then
    skipped=$((skipped+1)); continue
  fi
  checked=$((checked+1))
  if [ "$local_sum" != "$dump_sum" ]; then
    log "MISMATCH $snap_path"
    mismatch=$((mismatch+1))
  fi
done

rm -rf "$TARGET"

if [ "$mismatch" -gt 0 ]; then
  log "drill FAILED: $mismatch/$checked checksum mismatches"
  post_comms FAIL "$CHOSEN@${CHOSEN_SNAP:0:8}: $mismatch/$checked restored files failed checksum vs restic dump"
  echo "=== $(date -Is) FAIL: $mismatch mismatches ==="
  exit 1
fi

verdict="PASS repo=${CHOSEN##*/} snap=${CHOSEN_SNAP:0:8} size=$human files=$total_files checked=$checked skipped=$skipped"
log "drill $verdict"
post_comms PASS "$verdict"
echo "=== $(date -Is) $verdict ==="
exit 0
