#!/usr/bin/env bash
# Nightly MDDB backup on idc02 — local mddb-ops (:11025).
# mddb-embed :11028 leg dropped 2026-12-20 (plane retired, card
# mddb-embed-11028-retire-execution); cold copy at
# ~/backups/mddb-embed-11028-retired-20261220/ until ~2026-12-27.
#
#   1. PRIMARY: native /v1/backup. mddb >= 2.15.4 streams a consistent bbolt
#      copy to "<name>.tmp-<rand>" inside /app/backups, fsyncs+closes it,
#      then runs a full in-container integrity check (verifyDatabase child,
#      MDDB_VERIFY_TIMEOUT=6h) before renaming to <name>. On the ~12G embed
#      DB on this host's HDD that check can stall for hours — MEM-1919:
#      2026-12-06 the verify child sat at read=0%/futex-sleep 6+ min during
#      the 2.19.14 rollout and the runner pulled the staged .tmp instead.
#      So once the .tmp size is stable we take it and verify host-side:
#      gzip -t plus an uncompressed-size (ISIZE, size mod 4G) cross-check
#      against the staged size. When the server verify does finish inside
#      RENAME_GRACE_S the verified rename is used instead.
#   2. FALLBACK: file copy of mddb.db + open-verify in a throwaway
#      container — only for instances under FILECOPY_MAX_BYTES. Embed's
#      ~13G raw copy cannot fit this disk and its open-verify stalls the
#      same way, so it fails fast to the alert path instead of thrashing.
#
# Semantic tier lives elsewhere: ada-memory-backup.timer on tony-omen dumps
# all collections to JSON (chaba/backups/ada-memory/, mn01 mirror).
#
# NOTE: /v1/backup closes the connection with no HTTP response (curl exit
# 52) even on success — verify by files appearing, not curl status. The
# staged .tmp only renames after the server-side self-verify.
set -uo pipefail
umask 077            # backup artifacts contain DB contents — never world-readable

BK="${MDDB_BACKUP_DIR:-$HOME/mddb-backups}"
mkdir -p "$BK"
BASE="${MDDB_BACKUP_BASE:-http://100.123.163.11}"
INSTANCES="${MDDB_BACKUP_INSTANCES:-mddb-ops:11025}"
RENAME_GRACE_S="${MDDB_BACKUP_RENAME_GRACE_S:-300}"  # give the server verify this long before taking the staged .tmp
RENAME_WAIT_S="${MDDB_BACKUP_RENAME_WAIT_S:-900}"    # hard cap on waiting for the final name
STABLE_POLLS="${MDDB_BACKUP_STABLE_POLLS:-3}"        # .tmp size unchanged this many polls => copy done
POLL_S="${MDDB_BACKUP_POLL_S:-10}"
FILECOPY_MAX_BYTES="${MDDB_BACKUP_FILECOPY_MAX_BYTES:-2147483648}"  # 2G
VERIFY_IMAGE="${MDDB_BACKUP_VERIFY_IMAGE:-localhost/mddb:2.15.4-lsn}"
VERIFY_WAIT_S="${MDDB_BACKUP_VERIFY_WAIT_S:-1200}"

log() { echo "[$(date '+%F %T')] $*"; }

# staged_tmp <ctr> <name> — "<size> <path>" of the newest <name>.tmp-* in
# /app/backups, or nothing. backupFile fsyncs+closes the tmp before the
# verify child starts, so a stable size means the copy is complete.
staged_tmp() {
  podman exec "$1" sh -c '
    f=$(ls -t /app/backups/'"$2"'.tmp-* 2>/dev/null | head -1)
    [ -n "$f" ] && stat -c "%s %n" "$f"' 2>/dev/null
}

# pull_gz <ctr> <path> <dest> — gzip inside the container when the image has
# the applet so only compressed bytes cross the exec pipe (embed: ~12G ->
# ~2.3G); host-side gzip on cat is the fallback. Writes <dest> (.gz.tmp).
pull_gz() {
  local ctr="$1" path="$2" dest="$3"
  rm -f "$dest"
  if podman exec "$ctr" sh -c "gzip -1 -c '$path'" > "$dest" 2>/dev/null \
     && [ -s "$dest" ]; then
    return 0
  fi
  rm -f "$dest"
  if podman exec "$ctr" cat "$path" 2>/dev/null | gzip -1 > "$dest" \
     && [ -s "$dest" ]; then
    return 0
  fi
  rm -f "$dest"
  return 1
}

# accept_gz <gz.tmp> <final> <expected_raw|""> — gzip -t, then an
# uncompressed-size cross-check: gzip ISIZE (last 4 bytes, LE) is the input
# size mod 4G, so it must equal expected_raw mod 4G. Catches torn pulls
# (container died mid-stream, copy still growing despite the stable-size
# window). Moves into place only when both pass.
accept_gz() {
  local tmp="$1" final="$2" expect="${3:-}" usize
  [ -s "$tmp" ] || return 1
  gzip -t "$tmp" 2>/dev/null || { rm -f "$tmp"; return 1; }
  if [ -n "$expect" ]; then
    usize=$(tail -c 4 "$tmp" | od -An -tu4 | tr -d ' ')
    if [ -n "$usize" ] && [ "$usize" != "$(( expect % 4294967296 ))" ]; then
      log "WARNING: pulled payload $usize B != staged $expect B — torn pull" >&2
      rm -f "$tmp"; return 1
    fi
  fi
  mv "$tmp" "$final"
}

# clear_backups <ctr> — drop in-container staging and kill any leftover
# verifyDatabase child. The child holds the staged .tmp inode open after we
# rm /app/backups/*, so on a full disk it must die for the space to return.
clear_backups() {
  podman exec "$1" sh -c 'rm -f /app/backups/*' >/dev/null 2>&1 || true
  podman exec "$1" sh -c '
    for e in /proc/[0-9]*/environ; do
      if tr "\0" "\n" < "$e" 2>/dev/null | grep -q "^MDDB_INTERNAL_VERIFY_DB="; then
        p=${e%/environ}; p=${p#/proc/}
        kill "$p" 2>/dev/null && echo "killed verify child pid $p"
      fi
    done' >/dev/null 2>&1 || true
}

backup_instance() {
  local ctr="$1" port="$2"
  local name="${ctr}-$(date +%Y%m%d-%H%M)"
  local gz="$BK/$name.db.gz"

  # tier 1: native snapshot (server writes .tmp-*, verifies, renames)
  curl -s --max-time 60 "$BASE:$port/v1/backup?to=$name" || true

  # wall-clock deadlines, not poll counts — podman execs can take minutes
  # each on a loaded HDD, so "N polls" is not "N*POLL_S seconds"
  local end=$(( $(date +%s) + RENAME_WAIT_S ))
  local grace_end=$(( $(date +%s) + RENAME_GRACE_S ))
  local prev_size="" stable=0 size="" tpath="" st fsize
  while [ "$(date +%s)" -lt "$end" ]; do
    # verified rename landed?
    if podman exec "$ctr" test -s "/app/backups/$name" 2>/dev/null; then
      fsize=$(podman exec "$ctr" stat -c %s "/app/backups/$name" 2>/dev/null)
      if pull_gz "$ctr" "/app/backups/$name" "$gz.tmp" \
         && accept_gz "$gz.tmp" "$gz" "$fsize"; then
        clear_backups "$ctr"
        log "backup ok (native, server-verified): $gz ($(du -h "$gz" | cut -f1))"
        return 0
      fi
      clear_backups "$ctr"
      log "WARNING: $ctr verified-file pull failed" >&2
      return 1
    fi

    # staged .tmp tracking — size stable across STABLE_POLLS polls means
    # the consistent copy is complete (fsynced before verify starts)
    st=$(staged_tmp "$ctr" "$name")
    size="${st%% *}"; tpath="${st#* }"
    [ "$st" = "$size" ] && tpath=""   # no match -> st empty or size-only
    if [ -n "$size" ] && [ "$size" = "$prev_size" ]; then
      stable=$((stable + 1)); else stable=0; fi
    prev_size="$size"

    # copy done + rename grace elapsed -> take the staged .tmp
    if [ -n "$tpath" ] && [ "$stable" -ge "$STABLE_POLLS" ] \
       && [ "$(date +%s)" -ge "$grace_end" ]; then
      if pull_gz "$ctr" "$tpath" "$gz.tmp" && accept_gz "$gz.tmp" "$gz" "$size"; then
        clear_backups "$ctr"
        log "backup ok (staged .tmp, host-verified): $gz ($(du -h "$gz" | cut -f1))"
        return 0
      fi
      # pull failed — the verify may have renamed in the gap; re-check once
      if podman exec "$ctr" test -s "/app/backups/$name" 2>/dev/null; then
        continue
      fi
      break
    fi
    sleep "$POLL_S"
  done

  # rename never landed inside the wait — one last staged-.tmp attempt
  st=$(staged_tmp "$ctr" "$name")
  size="${st%% *}"; tpath="${st#* }"
  [ "$st" = "$size" ] && tpath=""
  if [ -n "$tpath" ] && pull_gz "$ctr" "$tpath" "$gz.tmp" \
     && accept_gz "$gz.tmp" "$gz" "$size"; then
    clear_backups "$ctr"
    log "backup ok (staged .tmp after wait, host-verified): $gz ($(du -h "$gz" | cut -f1))"
    return 0
  fi

  # tier 2: filecopy + open-verify fallback, only when the raw DB fits —
  # embed's ~13G cannot (this disk!) and its open-verify stalls the same
  # way, so it fails fast to the alert path instead of thrashing for hours.
  local expected
  expected=$(podman exec "$ctr" sh -c 'stat -c %s /app/data/mddb.db 2>/dev/null' | tail -1)
  if ! [[ "$expected" =~ ^[0-9]+$ ]] || [ "$expected" -gt "$FILECOPY_MAX_BYTES" ]; then
    log "WARNING: $ctr native+staged backup produced nothing; filecopy" \
        "skipped (db ${expected:-unknown}B > ${FILECOPY_MAX_BYTES}B cap)" >&2
    return 1
  fi

  log "WARNING: $ctr native backup produced no file — falling back to filecopy" >&2
  local fc="$BK/filecopy-$name.db" verify_ok=0 attempt
  rm -f "$fc"
  for attempt in 1 2 3; do
    podman exec "$ctr" cat /app/data/mddb.db > "$fc" 2>/dev/null \
      || podman cp "$ctr:/app/data/mddb.db" "$fc" 2>/dev/null || true
    [ -s "$fc" ] || { sleep 30; continue; }
    chmod 666 "$fc" 2>/dev/null || true
    if podman run -d --name mddb-backup-verify --rm --replace \
        -p 127.0.0.1:12223:12223 \
        -v "$BK:/backup:rw" --env MDDB_ADDR=0.0.0.0:12223 \
        --env MDDB_HTTP_ENABLED=true --env MDDB_GRPC_ENABLED=false \
        --env MDDB_MCP_ENABLED=false \
        --env MDDB_PATH=/backup/$(basename "$fc") \
        --env MDDB_AUTH_ENABLED=false \
        "$VERIFY_IMAGE" >/dev/null 2>&1; then
      # NoFreelistSync => open walks the whole B-tree (freelist rescan);
      # allow 20 min, not 60s
      for _ in $(seq 1 $((VERIFY_WAIT_S / 6))); do
        sleep 6
        if curl -s -m3 http://127.0.0.1:12223/v1/health 2>/dev/null \
           | grep -q healthy; then
          verify_ok=1; break
        fi
      done
    fi
    podman rm -f mddb-backup-verify >/dev/null 2>&1 || true
    if [ "$verify_ok" = 1 ]; then
      echo "filecopy verified: $fc (attempt $attempt)"
      break
    fi
    log "WARNING: $ctr filecopy attempt $attempt failed open-verify" >&2
    [ "$attempt" -lt 3 ] && sleep 30
  done
  if [ "$verify_ok" = 0 ]; then
    gzip -1 "$fc" 2>/dev/null && mv "$fc.gz" "$BK/$name.db.gz.UNVERIFIED" || rm -f "$fc"
    log "WARNING: $ctr filecopy failed open-verify after 3 attempts -> $name.db.gz.UNVERIFIED" >&2
    return 1
  fi
  gzip -1 "$fc" && mv "$fc.gz" "$gz"
  log "backup ok (filecopy, attempt $attempt, open-verified): $gz ($(du -h "$gz" | cut -f1))"
  return 0
}

rc=0
# drop debris from crashed runs before measuring anything
find "$BK" -name '*.tmp*' -mmin +120 -delete 2>/dev/null || true
for spec in $INSTANCES; do
  backup_instance "${spec%%:*}" "${spec##*:}" || rc=1
done

# retention: keep 3 days
find "$BK" -maxdepth 1 -type f -mtime +2 -delete || true
exit $rc
