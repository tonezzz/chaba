#!/usr/bin/env bash
# screen-blank-seat.sh — apply the X screen-blank timeout to the active
# graphical seat session on this host.
#
# Deployed by ansible/playbooks/host-login-screen.yml as
# ~/.local/bin/screen-blank-seat.sh, driven by screen-blank-seat.timer
# (reapplied every 15 min). The script re-probes the live session on every
# run, so it survives session-layout changes — new user, different VT,
# GDM vs SDDM — with no unit edits. No-ops cleanly when no graphical
# session exists, so the timer can stay armed across logins.
#
# Detection (learned on tony-dell 2026-12-01, OPS-1575):
#   * loginctl list-sessions -> best non-greeter x11/wayland session on a
#     seat (prefer Active=yes, then seat0).
#   * For X11 the loginctl Display property is often EMPTY; the reliable
#     mapping is the X server's controlling TTY: the Xorg/Xvfb process
#     serving :N sits on tty<VTNr> of the session. Its -auth flag names
#     the right Xauthority (GDM puts it at /run/user/<uid>/gdm/Xauthority).
#   * Every candidate (display, Xauthority) pair is verified with
#     `xset q` before use — stale /tmp/.X<n>-lock files and greeter
#     displays (root-owned vt7 :1, :1024+) are rejected by the probe.
#
# Usage:
#   screen-blank-seat.sh [--probe] [timeout_seconds]
#     --probe  print the detected session/display/xauthority and exit
#              (read-only; used for debugging and drift checks)
#   Env: SCREEN_BLANK_SECONDS (default 900 when no arg given)
set -u

MODE=apply
TIMEOUT_SEC="${SCREEN_BLANK_SECONDS:-900}"
for arg in "$@"; do
    case "$arg" in
        --probe) MODE=probe ;;
        *[!0-9]*) echo "screen-blank-seat: ignoring non-numeric arg: $arg" >&2 ;;
        *) TIMEOUT_SEC="$arg" ;;
    esac
done

log() { echo "screen-blank-seat: $*" >&2; }

# --- pick the best graphical session on a seat ------------------------------
best_sid='' best_score=-1
best_uid='' best_user='' best_type='' best_vt='' best_seat=''
while read -r sid uid user seat leader class tty idle since; do
    [ -n "${sid:-}" ] || continue
    [ "$seat" = "-" ] && continue
    [ "$class" = "greeter" ] && continue
    typ=$(loginctl show-session "$sid" -p Type --value 2>/dev/null)
    case "$typ" in x11|wayland) ;; *) continue ;; esac
    score=0
    [ "$(loginctl show-session "$sid" -p Active --value 2>/dev/null)" = "yes" ] && score=$((score+2))
    [ "$seat" = "seat0" ] && score=$((score+1))
    if [ "$score" -gt "$best_score" ]; then
        best_score=$score
        best_sid=$sid best_uid=$uid best_user=$user best_type=$typ best_seat=$seat
        best_vt=$(loginctl show-session "$sid" -p VTNr --value 2>/dev/null)
    fi
done < <(loginctl list-sessions --no-legend --no-pager 2>/dev/null)

if [ "$MODE" = probe ]; then
    printf 'session=%s user=%s uid=%s seat=%s type=%s vt=%s\n' \
        "$best_sid" "$best_user" "$best_uid" "$best_seat" "$best_type" "${best_vt:-}"
fi

[ -n "$best_sid" ] || { log "no graphical session on a seat; nothing to blank"; exit 0; }
[ "$best_type" = "x11" ] || {
    log "session $best_sid ($best_user/$best_type vt${best_vt:-?}) is not X11; xset n/a"
    [ "$MODE" = probe ] && { echo "display= xauthority="; exit 0; }
    exit 0
}

# --- candidate (display, xauthority) pairs, best first -----------------------
# Map X socket -> server pid for -auth extraction (own processes only, which
# is exactly the user-session case that matters here).
declare -A srv_pid=()
while read -r line; do
    case "$line" in *pid=*) ;; *) continue ;; esac
    sock=${line##*/tmp/.X11-unix/}; sock=${sock%% *}
    pid=${line##*pid=}; pid=${pid%%,*}
    srv_pid[$sock]=$pid
done < <(ss -xlp 2>/dev/null | grep '/tmp/.X11-unix/')

xauth_candidates() {
    # $1 = display (:N). Prints candidate Xauthority paths, best first.
    local d=$1 n=${1#:} pid dyn home
    dyn=''
    pid=${srv_pid[X$n]:-}
    if [ -n "$pid" ]; then
        dyn=$(tr '\0' '\n' <"/proc/$pid/cmdline" 2>/dev/null \
              | awk '/^-auth$/ {getline; print; exit}')
    fi
    [ -n "$dyn" ] && printf '%s\n' "$dyn"
    [ -n "$best_uid" ] && printf '%s\n' "/run/user/$best_uid/gdm/Xauthority" "/run/user/$best_uid/.Xauthority"
    if [ -n "$best_user" ]; then
        home=$(getent passwd "$best_user" 2>/dev/null | cut -d: -f6)
        [ -n "$home" ] && printf '%s\n' "$home/.Xauthority"
    fi
}

display_candidates() {
    # VT-matched display first (the session's own X server on tty$VTNr),
    # then the loginctl Display property, then every other X socket.
    local vt_tty="tty${best_vt:-}" sock pid pt d
    if [ -n "$best_vt" ]; then
        for sock in /tmp/.X11-unix/X*; do
            [ -S "$sock" ] || continue
            pid=${srv_pid[${sock##*/}]:-}
            [ -n "$pid" ] || continue
            pt=$(ps -o tty= -p "$pid" 2>/dev/null | tr -d ' ')
            [ "$pt" = "$vt_tty" ] && { printf '%s\n' ":${sock##*X}"; return; }
        done
    fi
    d=$(loginctl show-session "$best_sid" -p Display --value 2>/dev/null)
    case "$d" in :*) printf '%s\n' "$d"; return;; esac
    for sock in /tmp/.X11-unix/X*; do
        [ -S "$sock" ] && printf '%s\n' ":${sock##*X}"
    done
}

# --- verify candidates, pick the first working (display, xauthority) ---------
FOUND_D='' FOUND_A=''
while [ -z "$FOUND_D" ]; do
    read -r d || break
    [ -n "$d" ] || continue
    while read -r a; do
        [ -n "$a" ] || continue
        [ -e "$a" ] || continue
        if DISPLAY="$d" XAUTHORITY="$a" timeout 5 xset q >/dev/null 2>&1; then
            FOUND_D=$d FOUND_A=$a
            break
        fi
    done < <(xauth_candidates "$d")
done < <(display_candidates)

if [ "$MODE" = probe ]; then
    printf 'display=%s xauthority=%s\n' "$FOUND_D" "$FOUND_A"
    exit 0
fi

applied=0
if [ -n "$FOUND_D" ]; then
    if DISPLAY="$FOUND_D" XAUTHORITY="$FOUND_A" timeout 5 xset s "$TIMEOUT_SEC" "$TIMEOUT_SEC" >/dev/null 2>&1 \
    && DISPLAY="$FOUND_D" XAUTHORITY="$FOUND_A" timeout 5 xset s blank >/dev/null 2>&1 \
    && DISPLAY="$FOUND_D" XAUTHORITY="$FOUND_A" timeout 5 xset -dpms >/dev/null 2>&1; then
        log "applied ${TIMEOUT_SEC}s blank on $FOUND_D (session=$best_sid user=$best_user uid=$best_uid type=$best_type vt=${best_vt:-?} xa=$FOUND_A)"
        applied=1
    else
        log "xset q ok but apply failed on $FOUND_D (xa=$FOUND_A)"
    fi
fi

if [ "$applied" != 1 ]; then
    for sock in /tmp/.X11-unix/X*; do
        [ -e "/tmp/.X${sock##*X}-lock" ] && log "note: lock file /tmp/.X${sock##*X}-lock present but no working xset pair (possible stale lock)"
    done
    log "no reachable X display for session $best_sid ($best_user/$best_type)"
fi
exit 0
