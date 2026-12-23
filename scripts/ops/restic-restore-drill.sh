#!/usr/bin/env bash
# restic-restore-drill.sh — monthly restore drill for the tony-dell
# /dell-backup restic repos (card gdrive-dr-backup-tier, OPS-2078
# verifies-by-surface pattern: prove the backup by restoring it, not by
# trusting the producer).
#
# What it does (runs on tony-dell via the restic-restore-drill.timer,
# monthly first-Sunday — see ssot.jobs.yml; cadence dropped
# quarterly->monthly by card backup-file-tier-restore-proof while the
# DR tier is new):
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
#   5. FILE-TIER leg (card backup-file-tier-restore-proof): for each
#      declared restic-gdrive-mirror SYNC leg (name|type|src|dst —
#      mddb dumps, secrets, vaults -> gdrive:chaba-*) take the NEWEST
#      remote object and verify it against the source — a silently
#      corrupt sync looks green until needed. Content proof tiers:
#      streamed `rclone cat | md5sum` pull-verify <=64MiB, stored
#      gdrive MD5 vs source md5sum <=4GiB, size+mtime sanity above.
#      A source file newer than its remote copy is reported LAG (the
#      nightly mirror owns sync freshness), not FAIL.
#   6. post the verdict to card comms via board-api (/comment), then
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
#   RESTIC_DRILL_FILETIER     0 disables the file-tier leg (default 1)
#   RESTIC_DRILL_SYNC_LEGS    override the sync-leg list (whitespace-
#                             separated name|type|src|dst; default: the
#                             mirror's ~/.config/restic-gdrive-mirror.env
#                             RESTIC_GDRIVE_SYNC_LEGS, else built-ins)
#   RESTIC_DRILL_RCLONE       rclone binary override
#   RESTIC_DRILL_FILETIER_STREAM_MAX  pull-verify size cap, bytes
#                             (default 67108864 = 64MiB)
#   RESTIC_DRILL_FILETIER_HASH_MAX    content-hash size cap, bytes
#                             (default 4294967296 = 4GiB)
#   RESTIC_DRILL_FILETIER_LAG_S       src-newer-than-remote slack, sec
#                             (default 5)
#   RESTIC_DRILL_FILETIER_MTIME_TOL   size+mtime fallback tolerance,
#                             sec (default 120)
#   RESTIC_DRILL_FILETIER_CANDIDATES  newest-remote objects checked per
#                             leg until one has a source counterpart
#                             (default 8 — ssh legs accumulate orphans)
#
# Exit 0 = drill passed (or was cleanly skipped — no candidates);
# exit 1 = drill FAILED (posted to card comms as FAIL — a file-tier
# FAIL escalates the verdict the same way).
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
  # $1 = PASS|FAIL|SKIP, $2 = detail text. The file-tier leg's verdict
  # rides the same post (one drill, one comms) and escalates the
  # headline verdict to FAIL when it fails.
  local verdict="$1" detail="$2"
  BOARD_API="$BOARD_API" CARD_ID="$CARD" VERDICT="$verdict" DETAIL="$detail" \
    FT_STATUS="${FILE_TIER_STATUS:-}" FT_DETAIL="${FILE_TIER_DETAIL:-}" \
    python3 - <<'PY' || true
import json, os, urllib.request
from datetime import datetime
api = os.environ["BOARD_API"].rstrip("/")
verdict = os.environ["VERDICT"]
ft_status = os.environ.get("FT_STATUS", "")
ft_detail = os.environ.get("FT_DETAIL", "")
if ft_status == "FAIL" and verdict != "FAIL":
    verdict = "FAIL"
text = "restic-restore-drill %s %s @%s: %s" % (
    datetime.now().strftime("%Y-%m-%d"), verdict,
    os.uname().nodename, os.environ["DETAIL"][:1200])
if ft_status:
    text += " || file-tier %s: %s" % (ft_status, ft_detail[:600])
body = {"id": os.environ["CARD_ID"], "from": "chaba", "text": text}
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

# ---- file-tier sync-leg proof (card backup-file-tier-restore-proof) ----
# The restic legs above prove repo restores; the plain-file sync legs
# (restic-gdrive-mirror.sh leg C — mddb dumps / secrets / vaults ->
# gdrive:chaba-*) never had a restore verified: a silently corrupt
# sync looks green until needed. For each declared leg (name|type|src|
# dst — the same spec format the mirror parses) we take the NEWEST
# object in the gdrive dst and check it against the source:
#   size <= STREAM_MAX: stream-pull `rclone cat | md5sum` — proves the
#     bytes are retrievable AND match the stored gdrive MD5; then
#     stored-md5 vs source-md5 proves the sync landed the right bytes.
#   size <= HASH_MAX: stored gdrive MD5 vs source-side md5sum (the
#     upload hash is gdrive metadata — no download needed).
#   larger / hashless: size + modtime sanity.
# A source file NEWER than its remote copy means the nightly mirror
# hasn't landed the change yet — reported LAG, not FAIL (the mirror's
# own heartbeat owns sync freshness). Leg specs come from
# RESTIC_DRILL_SYNC_LEGS, else ~/.config/restic-gdrive-mirror.env
# RESTIC_GDRIVE_SYNC_LEGS (set-but-empty disables leg C in the mirror
# and here), else the mirror's built-in defaults.

FILE_TIER_STATUS=""
FILE_TIER_DETAIL=""

RCLONE="${RESTIC_DRILL_RCLONE:-$(command -v rclone 2>/dev/null || true)}"
[ -n "$RCLONE" ] || RCLONE="$HOME_DIR/.local/bin/rclone"
FILETIER_STREAM_MAX="${RESTIC_DRILL_FILETIER_STREAM_MAX:-67108864}"
FILETIER_HASH_MAX="${RESTIC_DRILL_FILETIER_HASH_MAX:-4294967296}"
FILETIER_LAG_S="${RESTIC_DRILL_FILETIER_LAG_S:-5}"
FILETIER_MTIME_TOL="${RESTIC_DRILL_FILETIER_MTIME_TOL:-120}"
FILETIER_CANDIDATES="${RESTIC_DRILL_FILETIER_CANDIDATES:-8}"

filetier_specs() {
  # echoes whitespace-separated name|type|src|dst leg specs
  if [ -n "${RESTIC_DRILL_SYNC_LEGS:-}" ]; then
    printf '%s\n' "$RESTIC_DRILL_SYNC_LEGS"; return 0
  fi
  local conf="$HOME_DIR/.config/restic-gdrive-mirror.env" out
  if [ -f "$conf" ]; then
    out="$(bash -c 'set -a; . "$1" 2>/dev/null
      if [ "${RESTIC_GDRIVE_SYNC_LEGS+x}" = x ]; then
        printf "__SET__\n%s" "$RESTIC_GDRIVE_SYNC_LEGS"
      else
        printf "__UNSET__"
      fi' _ "$conf" 2>/dev/null)"
    case "$out" in
      __SET__*) printf '%s\n' "${out#__SET__}"; return 0 ;;
    esac
  fi
  # built-in defaults — keep in sync with build_sync_legs() in
  # restic-gdrive-mirror.sh
  cat <<EOF
mddb-backups-idc03|ssh|idc02:~/mddb-backups-idc03|gdrive:chaba-mddb-backups/
secrets-backup|ssh|idc02:~/secrets-backup|gdrive:chaba-secrets-backup/
obsidian-vault|ssh|idc03:~/obsidian-backups|gdrive:chaba-obsidian-backups/
ansible-vault|local|$HOME_DIR/CascadeProjects/chaba/ansible/inventory|gdrive:chaba-vault/ansible-inventory/
EOF
}

remote_newest() {
  # $1 = dst rclone path, $2 = max candidates -> up to K lines of
  # "rel|size|mtime_epoch|md5", newest first. rc!=0 on listing
  # failure, rc=2 when the dst has no files at all.
  #
  # Why K>1: ssh-type legs stage through
  # /dell-backup/gdrive-mirror-staging before `rclone sync`. Until
  # 2026-12-13 the staging rsync had no --delete, so files deleted at
  # the producer stayed in staging and therefore in gdrive FOREVER;
  # the newest remote object could legitimately have no source
  # counterpart. rsync -a --delete (card
  # gdrive-mirror-staging-orphan-accumulation) now purges those on the
  # next mirror run, but pre-existing orphans can linger until then —
  # the drill still verifies the newest object that DOES.
  "$RCLONE" lsjson --recursive --hash --contimeout 15s "$1" 2>/dev/null \
    | python3 -c 'import json,sys
from datetime import datetime
K=int(sys.argv[1])
def ep(f):
    try:
        return int(datetime.fromisoformat(
            str(f.get("ModTime","")).replace("Z","+00:00")
        ).timestamp())
    except Exception:
        return 0
try:
    items=json.load(sys.stdin)
except Exception:
    sys.exit(1)
files=[f for f in items if isinstance(f,dict) and not f.get("IsDir")]
if not files:
    sys.exit(2)
files.sort(key=lambda x:(ep(x),x.get("Size") or 0),reverse=True)
for f in files[:K]:
    h=f.get("Hashes") or {}
    md5=str(h.get("MD5") or h.get("md5") or "").lower()
    print("%s|%s|%s|%s"%(f.get("Path",""),f.get("Size",-1),ep(f),md5))' "$2"
}

remote_pull_hash() {
  # $1 = dst root, $2 = rel path -> md5 of the streamed object
  "$RCLONE" cat --contimeout 15s "$1/$2" 2>/dev/null | md5sum | awk '{print $1}'
}

src_meta() {
  # $1=type $2=src-spec $3=rel -> "size|mtime_epoch" ; rc: 0 ok,
  # 2 = no counterpart file, 3 = source unreachable, 4 = source dir
  # absent (the mirror SKIPs those legs — so do we)
  local type="$1" src="$2" rel="$3"
  case "$type" in
    local)
      [ -d "$src" ] || return 4
      local f="$src/$rel"
      [ -f "$f" ] || return 2
      stat -c '%s|%Y' "$f" 2>/dev/null
      ;;
    ssh)
      # rpath may start with ~ — stays unquoted remote-side so the
      # remote shell expands it (same exposure as the mirror's own
      # `test -d $2`; backup artifact names carry no spaces)
      local host="${src%%:*}" rpath="${src#*:}"
      local out rc=0
      out="$(ssh -n -o BatchMode=yes -o ConnectTimeout=10 "$host" \
        "test -d $rpath 2>/dev/null || exit 4; stat -c '%s|%Y' -- $rpath/$rel 2>/dev/null" \
        2>/dev/null)" || rc=$?
      case "$rc" in
        0)   printf '%s\n' "$out" ;;
        4)   return 4 ;;
        255) return 3 ;;
        *)   return 2 ;;
      esac
      ;;
    rclone)
      local f="${src%/}/$rel"
      "$RCLONE" lsjson --hash --contimeout 15s "$f" 2>/dev/null \
        | python3 -c 'import json,sys
from datetime import datetime
try:
    items=[i for i in json.load(sys.stdin) if not i.get("IsDir")]
    if not items: sys.exit(2)
    f=items[0]
    mt=0
    try:
        mt=int(datetime.fromisoformat(
            str(f.get("ModTime","")).replace("Z","+00:00")
        ).timestamp())
    except Exception:
        pass
    print("%s|%s"%(f.get("Size",-1),mt))
except SystemExit:
    raise
except Exception:
    sys.exit(1)'
      ;;
    *) return 1 ;;
  esac
}

src_hash() {
  # $1=type $2=src-spec $3=rel -> md5 hex of the source file
  local type="$1" src="$2" rel="$3"
  case "$type" in
    local)
      md5sum "$src/$rel" 2>/dev/null | awk '{print $1}'
      ;;
    ssh)
      local host="${src%%:*}" rpath="${src#*:}"
      ssh -n -o BatchMode=yes -o ConnectTimeout=10 "$host" \
        "md5sum -- $rpath/$rel" 2>/dev/null | awk '{print $1}'
      ;;
    rclone)
      "$RCLONE" hashsum MD5 --contimeout 15s "${src%/}/$rel" 2>/dev/null \
        | awk '{print $1}'
      ;;
  esac
}

filetier_object_verdict() {
  # $1=type $2=src $3=dst_root $4=rel $5=rsize $6=rmtime $7=rmd5
  # $8=ssize $9=smtime -> echoes "STATUS|detail" for one remote object
  # that has a producer-side counterpart
  local type="$1" src="$2" dst_root="$3" rel="$4"
  local rsize="$5" rmtime="$6" rmd5="$7" ssize="$8" smtime="$9"

  # source newer than the remote copy -> the nightly sync hasn't
  # landed this change yet: lag, not corruption (mirror heartbeat
  # owns freshness)
  local lag=0
  if [ "$smtime" -gt 0 ] 2>/dev/null && [ "$rmtime" -gt 0 ] 2>/dev/null \
     && [ "$smtime" -gt $(( rmtime + FILETIER_LAG_S )) ]; then
    lag=1
  fi

  # remote integrity — stream-pull small objects to prove the bytes
  # are retrievable AND match the stored gdrive hash; independent of
  # source freshness so it runs before the lag gates
  local rhash="$rmd5" pulled=""
  if [ "$rsize" -ge 0 ] 2>/dev/null && [ "$rsize" -le "$FILETIER_STREAM_MAX" ]; then
    pulled="$(remote_pull_hash "$dst_root" "$rel")" || {
      printf 'FAIL|rclone cat pull failed (%s)' "$rel"; return 0; }
    if [ -n "$rmd5" ] && [ "$pulled" != "$rmd5" ]; then
      printf 'FAIL|pulled md5 != stored md5 — gdrive object corrupt (%s)' \
        "$rel"; return 0
    fi
    [ -n "$rhash" ] || rhash="$pulled"
  fi

  # size gate — a mismatch on an unchanged (non-lag) source means the
  # remote object diverged: corruption, not pending sync
  if [ "$lag" = 0 ] && [ "$rsize" -ge 0 ] 2>/dev/null \
     && [ "$ssize" -ge 0 ] 2>/dev/null && [ "$rsize" != "$ssize" ]; then
    printf 'FAIL|size mismatch remote=%s source=%s (%s)' \
      "$rsize" "$ssize" "$rel"; return 0
  fi

  local smd5=""
  if [ -n "$rhash" ] && [ "$rsize" -ge 0 ] 2>/dev/null \
     && [ "$rsize" -le "$FILETIER_HASH_MAX" ]; then
    smd5="$(src_hash "$type" "$src" "$rel")"
  fi

  local hsize
  hsize="$(numfmt --to=iec "$rsize" 2>/dev/null || echo "${rsize}B")"
  if [ -n "$rhash" ] && [ -n "$smd5" ]; then
    if [ "$smd5" = "$rhash" ]; then
      local how="md5-ok"; [ -n "$pulled" ] && how="pull-verified"
      printf 'PASS|%s %s (%s)' "$how" "$rel" "$hsize"
    elif [ "$lag" = 1 ]; then
      printf 'LAG|source newer than remote copy — sync pending (%s)' "$rel"
    else
      printf 'FAIL|content md5 mismatch, source not newer — not sync lag (%s)' \
        "$rel"
    fi
    return 0
  fi

  # size+mtime sanity fallback (oversize files / missing hashes)
  if [ "$lag" = 1 ]; then
    printf 'LAG|source newer than remote copy — sync pending (%s)' "$rel"
    return 0
  fi
  local dt=999999999
  if [ "$smtime" -gt 0 ] 2>/dev/null && [ "$rmtime" -gt 0 ] 2>/dev/null; then
    dt=$(( smtime - rmtime )); [ "$dt" -lt 0 ] && dt=$(( -dt ))
  fi
  if [ "$dt" -le "$FILETIER_MTIME_TOL" ]; then
    printf 'PASS|size+mtime ok %s (%s)' "$rel" "$hsize"
  else
    printf 'FAIL|size/mtime mismatch remote=%s@%s source=%s@%s (%s)' \
      "$rsize" "$rmtime" "$ssize" "$smtime" "$rel"
  fi
}

check_filetier_leg() {
  # $1 = name|type|src|dst -> echoes "STATUS|detail"
  local spec="$1" name type src dst
  IFS='|' read -r name type src dst <<<"$spec"
  local dst_root="${dst%/}"
  local listing
  listing="$(remote_newest "$dst_root" "$FILETIER_CANDIDATES")" || {
    printf 'FAIL|gdrive dst unreadable/empty (%s)' "$dst_root"
    return 0; }
  [ -n "$listing" ] || {
    printf 'FAIL|gdrive dst has no files (%s)' "$dst_root"; return 0; }

  # ssh legs stage through gdrive-mirror-staging; dst can still hold
  # orphans whose producer-side file was deleted (pre-2026-12-13
  # staging rsync had no --delete; the fix purges them on the next
  # mirror run but this drill must tolerate the window). Verify the
  # newest object that still has a counterpart; count the orphans
  # skipped on the way.
  local orphans=0 rel rsize rmtime rmd5
  local smeta src_rc ssize smtime res
  while IFS='|' read -r rel rsize rmtime rmd5; do
    [ -n "$rel" ] || continue
    src_rc=0
    smeta="$(src_meta "$type" "$src" "$rel" </dev/null)" || src_rc=$?
    case "$src_rc" in
      3) printf 'FAIL|source host unreachable'; return 0 ;;
      4) printf 'SKIP|source dir absent (%s)' "$src"; return 0 ;;
      2) orphans=$((orphans+1)); continue ;;
      0) ;;
      *) printf 'FAIL|src_meta rc=%d for %s' "$src_rc" "$rel"; return 0 ;;
    esac
    [ -n "$smeta" ] || {
      printf 'FAIL|source stat failed for %s' "$rel"; return 0; }
    ssize="${smeta%%|*}"; smtime="${smeta#*|}"
    res="$(filetier_object_verdict "$type" "$src" "$dst_root" "$rel" \
      "$rsize" "$rmtime" "$rmd5" "$ssize" "$smtime")"
    [ "$orphans" -gt 0 ] && res="$res (+$orphans orphan(s) skipped)"
    printf '%s' "$res"
    return 0
  done <<<"$listing"
  printf 'FAIL|no source-verifiable object in newest %d remote file(s) (%d orphan(s))' \
    "$FILETIER_CANDIDATES" "$orphans"
}

file_tier_check() {
  # populates FILE_TIER_STATUS (PASS|FAIL|SKIP) + FILE_TIER_DETAIL
  if [ "${RESTIC_DRILL_FILETIER:-1}" = "0" ]; then
    FILE_TIER_STATUS="SKIP"; FILE_TIER_DETAIL="disabled (RESTIC_DRILL_FILETIER=0)"
    return 0
  fi
  if [ ! -x "$RCLONE" ]; then
    FILE_TIER_STATUS="FAIL"; FILE_TIER_DETAIL="rclone binary missing ($RCLONE)"
    return 0
  fi
  local remotes
  remotes="$("$RCLONE" listremotes 2>/dev/null)"
  if [ -z "$remotes" ]; then
    FILE_TIER_STATUS="FAIL"; FILE_TIER_DETAIL="no rclone remotes configured"
    return 0
  fi
  local specs spec
  specs="$(filetier_specs)"
  local -a legs=()
  for spec in $specs; do [ -n "$spec" ] && legs+=("$spec"); done
  if [ "${#legs[@]}" -eq 0 ]; then
    FILE_TIER_STATUS="SKIP"; FILE_TIER_DETAIL="no sync legs declared"
    return 0
  fi
  local -a results=()
  local fails=0 lags=0 skips=0 checked=0 res st det
  for spec in "${legs[@]}"; do
    # dst is the last |-field; its rclone remote (name:) must exist —
    # catches a renamed/lost gdrive: remote per leg, and lets
    # RESTIC_DRILL_SYNC_LEGS point at non-gdrive backends for tests
    local dst="${spec##*|}" remote=""
    case "$dst" in *:*) remote="${dst%%:*}:" ;; esac
    if [ -n "$remote" ] \
       && ! printf '%s\n' "$remotes" | grep -qxF "$remote"; then
      st="FAIL"; det="rclone remote not configured ($remote)"
    else
      res="$(check_filetier_leg "$spec")"
      st="${res%%|*}"; det="${res#*|}"
    fi
    results+=("${spec%%|*}=${st} ${det}")
    log "file-tier ${spec%%|*}: $st $det"
    [ "$st" = "FAIL" ] && fails=$((fails+1))
    [ "$st" = "LAG" ] && lags=$((lags+1))
    if [ "$st" = "SKIP" ]; then skips=$((skips+1)); else checked=$((checked+1)); fi
  done
  local IFS=';'
  FILE_TIER_DETAIL="${results[*]}"
  [ "$lags" -gt 0 ] && FILE_TIER_DETAIL="$FILE_TIER_DETAIL ($lags leg(s) lagging sync)"
  [ "$skips" -gt 0 ] && FILE_TIER_DETAIL="$FILE_TIER_DETAIL ($skips skipped)"
  if [ "$fails" -gt 0 ]; then
    FILE_TIER_STATUS="FAIL"
  elif [ "$checked" -eq 0 ]; then
    FILE_TIER_STATUS="SKIP"   # every leg skipped — nothing verified
  else
    FILE_TIER_STATUS="PASS"
  fi
}

file_tier_check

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
  # the file-tier leg still ran — its FAIL fails the drill
  [ "$FILE_TIER_STATUS" = "FAIL" ] && exit 1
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
# a file-tier FAIL escalates the posted verdict to FAIL — exit matches
[ "$FILE_TIER_STATUS" = "FAIL" ] && exit 1
exit 0
