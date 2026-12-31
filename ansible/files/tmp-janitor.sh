#!/usr/bin/env bash
# chaba-tmp-janitor — size-triggered cleaner for tmpfs /tmp on usrquota hosts.
#
# Why: 2026-12-31 tony-dell devin-desktop would not boot — Chromium's
# font_data_service CHECK-failed on "Disk quota exceeded (122)" because
# /tmp (tmpfs, usrquota) was full of stale session dirs (~6G). Ubuntu's
# systemd-tmpfiles-clean only removes /tmp entries older than 10 days —
# far too slow for ~1-6G/day accumulation on the desktop fleet.
#
# Policy:
#   - No-op unless /tmp is tmpfs AND usage >= TMP_JANITOR_HIGH_PCT.
#   - Only removes TOP-LEVEL /tmp entries untouched for >= MIN_AGE_HOURS.
#   - Deletes largest-first until usage <= TMP_JANITOR_TARGET_PCT.
#   - Never touches dot-entries, systemd-private-*, .X11-unix/.ICE-unix,
#     or anything modified inside the age window (live work protection).
#   - Never touches git checkouts (.git file = linked worktree/submodule,
#     .git dir = clone) — they can hold uncommitted/unpushed work
#     (SYS-3853: /tmp/pr580 nearly got reaped while PR #580 was open).
#   - TMP_JANITOR_EXCLUDE: space-separated globs matched on the entry
#     basename for one-off live paths the age check can't protect.
#
# Installed by ansible/playbooks/tmp-janitor.yml; runs from
# chaba-tmp-janitor.timer (every 30 min). Env overrides are for the
# systemd unit's Environment= or manual dry-runs:
#   TMP_JANITOR_DRY_RUN=1 bash chaba-tmp-janitor.sh   # report only
set -euo pipefail

TMP_DIR="${TMP_JANITOR_DIR:-/tmp}"
HIGH_PCT="${TMP_JANITOR_HIGH_PCT:-65}"
TARGET_PCT="${TMP_JANITOR_TARGET_PCT:-50}"
MIN_AGE_HOURS="${TMP_JANITOR_MIN_AGE_HOURS:-24}"
DRY_RUN="${TMP_JANITOR_DRY_RUN:-0}"
LOCK_FILE="${TMP_JANITOR_LOCK:-/run/chaba-tmp-janitor.lock}"
EXCLUDE_GLOBS="${TMP_JANITOR_EXCLUDE:-}"

log() { echo "$(date -Iseconds) tmp-janitor: $*"; }

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
    log "another run holds the lock — exiting"
    exit 0
fi

# Only tmpfs /tmp has the usrquota trap; disk-backed /tmp is self-limiting.
FSTYPE=$(findmnt -n -o FSTYPE --target "$TMP_DIR" 2>/dev/null || true)
if [ "$FSTYPE" != "tmpfs" ]; then
    log "$TMP_DIR is $FSTYPE, not tmpfs — nothing to do"
    exit 0
fi

PCT=$(df --output=pcent "$TMP_DIR" | tail -1 | tr -dc '0-9')
if [ "${PCT:-0}" -lt "$HIGH_PCT" ]; then
    log "$TMP_DIR at ${PCT}% (< ${HIGH_PCT}%) — no-op"
    exit 0
fi
log "$TMP_DIR at ${PCT}% (>= ${HIGH_PCT}%) — scanning for stale entries"

# Top-level candidates only, untouched for MIN_AGE_HOURS. Hidden/system
# entries are excluded: sockets and per-boot dirs must never be reaped.
mapfile -t CANDIDATES < <(
    find "$TMP_DIR" -mindepth 1 -maxdepth 1 \
        -mmin "+$((MIN_AGE_HOURS * 60))" \
        ! -name '.*' ! -name 'systemd-private-*' \
        -printf '%s %p\n' 2>/dev/null \
    | sort -rn \
    | cut -d' ' -f2-
)

if [ "${#CANDIDATES[@]}" -eq 0 ]; then
    log "no stale entries older than ${MIN_AGE_HOURS}h — cannot reduce"
    exit 0
fi

is_excluded() {
    local name="$1" pat
    for pat in $EXCLUDE_GLOBS; do
        # shellcheck disable=SC2053  # glob match is the point
        [ "$name" = $pat ] && return 0
    done
    return 1
}

freed_kb=0
skipped=0
for path in "${CANDIDATES[@]}"; do
    cur=$(df --output=pcent "$TMP_DIR" | tail -1 | tr -dc '0-9')
    [ "${cur:-100}" -le "$TARGET_PCT" ] && break
    name=$(basename -- "$path")
    if [ -e "$path/.git" ]; then
        log "skip $path — git checkout (worktree/clone), may hold uncommitted work"
        skipped=$((skipped + 1))
        continue
    fi
    if is_excluded "$name"; then
        log "skip $path — matches TMP_JANITOR_EXCLUDE"
        skipped=$((skipped + 1))
        continue
    fi
    # du can print a valid total then exit non-zero on unreadable
    # subdirs — under pipefail the bare substitution would abort the
    # whole sweep via set -e, and '|| echo 0' appended a second line
    # that poisoned the arithmetic (2026-12-31: /tmp/snap-private-tmp
    # killed the sweep at candidate ~560/4400). head -1 + '|| true' +
    # numeric guard keeps size_kb a single integer and the loop alive.
    size_kb=$(du -sk "$path" 2>/dev/null | head -1 | cut -f1 || true)
    [[ "$size_kb" =~ ^[0-9]+$ ]] || size_kb=0
    if [ "$DRY_RUN" = "1" ]; then
        log "DRY-RUN would remove $path (${size_kb}K)"
    else
        rm -rf -- "$path" && log "removed $path (${size_kb}K)"
    fi
    freed_kb=$((freed_kb + size_kb))
done

end=$(df --output=pcent "$TMP_DIR" | tail -1 | tr -dc '0-9')
log "done: freed ~${freed_kb}K, skipped ${skipped} protected, $TMP_DIR now at ${end}% (target <= ${TARGET_PCT}%)"
