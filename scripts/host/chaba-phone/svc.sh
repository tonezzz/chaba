#!/data/data/com.termux/files/usr/bin/bash
# svc.sh — chaba-phone leaf-service SUPERVISOR DAEMON (OPS-3008 reconcile).
#
# One process owns every leaf service declared in ~/.chaba-services.conf
# (sshd, phoneapp.py, telemetry.py, nest-agent.py, opencode-proxy).
# Asymmetric hierarchy: svc.sh supervises ALL leaves INCLUDING
# nest-agent.py; nest-agent.py only watches THAT svc.sh stays alive
# (last-resort -> start-all.sh). start-all.sh is the flock-serialized
# launcher that spawns THIS daemon; it never supervises leaves itself.
#
# Restart policy: a leaf that dies is respawned on the next tick (10s).
# Consecutive quick failures escalate: >=3 fails -> 5min cooldown so a
# crashing service can't hot-loop the MT6768. A service that stays up
# >=90s resets its fail counter (normal kill -> fast respawn).
#
# Single instance: holds flock on ~/.svc-daemon.lock for life — a second
# svc.sh exits immediately. start-all.sh and nest-agent.py test the same
# lock for liveness.
#
# Deployed as ~/svc.sh on the phone; canonical copy in the chaba repo at
# scripts/host/chaba-phone/svc.sh. Do not edit on-device — edit the repo
# copy and redeploy (scripts/host/chaba-phone/deploy-stack.sh).

set -u

# Termux context is minimal under boot/watchdog paths — pin PATH.
export PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
export HOME="${HOME:-/data/data/com.termux/files/home}"
export PATH="$PREFIX/bin:$PATH"

CONF="$HOME/.chaba-services.conf"
STATE_DIR="$HOME/.svc-state"
LOG="$HOME/svc.log"
LOCK="$HOME/.svc-daemon.lock"
PIDFILE="$HOME/.svc-daemon.pid"

TICK=10               # supervisor loop cadence (s)
STABLE_S=90           # uptime that resets the fail counter
MAX_FAILS=3           # quick fails before cooldown
COOLDOWN_S=300        # cooldown after MAX_FAILS (s)
HEALTH_EVERY=60       # health-url probe cadence (s)
HEALTH_FAILS_MAX=3    # consecutive non-200s before health restart
LOG_MAX=524288        # svc.log rotation threshold (512K)

mkdir -p "$STATE_DIR" 2>/dev/null

# ---------- logging (bounded) ----------
# log() writes ONE line to stdout; start-all.sh redirects the daemon's
# stdout+stderr to ~/svc.log (single copy — do NOT also append here).
# Rotation still lives here so it works regardless of redirect target.
log() {
    local line
    line="$(date '+%Y-%m-%dT%H:%M:%S%z') svc[$$] $*"
    if [ -f "$LOG" ] && [ "$(wc -c <"$LOG" 2>/dev/null || echo 0)" -gt "$LOG_MAX" ]; then
        mv -f "$LOG" "$LOG.1" 2>/dev/null
    fi
    echo "$line"
}

# ---------- single instance ----------
exec 8>>"$LOCK"
if ! flock -n 8; then
    echo "svc.sh: another supervisor holds $LOCK — exiting" >&2
    exit 0
fi
echo $$ >"$PIDFILE"
trap 'rm -f "$PIDFILE"; exit 0' TERM INT
log "svc.sh supervisor start (pid $$, tick=${TICK}s, conf=$CONF)"

# ---------- state helpers ----------
sf() { # <name> <field> <default> — empty-safe read of state file
    local v
    v=$(cat "$STATE_DIR/$1.$2" 2>/dev/null)
    echo "${v:-$3}"
}
sw() { echo "$3" >"$STATE_DIR/$1.$2"; }   # sw <name> <field> <value>

# ---------- liveness checks ----------
# pgrep_alive <ere[,ere...]> — OR over comma-separated ERE alternatives.
# read -a (no glob, no word-split surprises); patterns live in the conf,
# never on this cmdline, and pgrep never matches itself.
pgrep_alive() {
    local -a pats=()
    IFS=',' read -ra pats <<< "$1"
    local pat
    for pat in "${pats[@]}"; do
        [ -n "$pat" ] || continue
        if pgrep -f "$pat" >/dev/null 2>&1; then
            return 0
        fi
    done
    return 1
}

# tcp_alive <port> — connect 127.0.0.1:<port> and require banner bytes.
# Distinguishes a live daemon from a frozen one (kernel accepts, no data).
tcp_alive() {
    local port="${1#tcp:}"
    timeout 5 bash -c "exec 3<>/dev/tcp/127.0.0.1/$port && head -c 8 <&3" \
        2>/dev/null | grep -q .
}

alive() { # <check-field>
    case "$1" in
        tcp:*) tcp_alive "$1" ;;
        pgrep:*) pgrep_alive "${1#pgrep:}" ;;
        *) return 1 ;;
    esac
}

# kill_check <check-field> — kill processes matching a pgrep check (health
# restart path). tcp checks have no pattern -> skipped by caller.
kill_check() {
    local -a pats=()
    IFS=',' read -ra pats <<< "${1#pgrep:}"
    local pat
    for pat in "${pats[@]}"; do
        [ -n "$pat" ] && pkill -f "$pat" 2>/dev/null
    done
    return 0
}

# ---------- per-service tick ----------
svc_tick() { # name check require cmd health
    local name="$1" check="$2" req="$3" cmd="$4" health="$5"
    local now fails cd_until spawned lastlog
    now=$(date +%s)

    if alive "$check"; then
        # stability: up >= STABLE_S -> clear quick-fail counter
        spawned=$(sf "$name" spawned 0)
        fails=$(sf "$name" fails 0)
        if [ "$fails" -gt 0 ] && [ $((now - spawned)) -ge "$STABLE_S" ]; then
            sw "$name" fails 0
        fi
        return 0
    fi

    # dead — cooldown gate
    fails=$(sf "$name" fails 0)
    cd_until=$(sf "$name" cooldown 0)
    if [ "$now" -lt "$cd_until" ]; then
        lastlog=$(sf "$name" cdlog 0)
        if [ $((now - lastlog)) -ge "$COOLDOWN_S" ]; then
            log "$name dead — cooldown until $cd_until (fails=$fails)"
            sw "$name" cdlog "$now"
        fi
        return 0
    fi

    # require-path gate (retired/missing files self-disable; expand leading $HOME)
    case "$req" in
        '$HOME/'*) req="$HOME/${req#\$HOME/}" ;;
        '${HOME}/'*) req="$HOME/${req#\$\{HOME\}/}" ;;
    esac
    if [ "$req" != "-" ] && [ ! -e "$req" ]; then
        lastlog=$(sf "$name" reqlog 0)
        if [ $((now - lastlog)) -ge 3600 ]; then
            log "$name skipped — require-path missing: $req"
            sw "$name" reqlog "$now"
        fi
        return 0
    fi

    fails=$((fails + 1))
    sw "$name" fails "$fails"
    sw "$name" spawned "$now"
    sw "$name" hf 0
    if [ "$fails" -ge "$MAX_FAILS" ]; then
        sw "$name" cooldown $((now + COOLDOWN_S))
        sw "$name" cdlog 0
        log "$name fail #$fails — last spawn, cooldown ${COOLDOWN_S}s armed"
    else
        log "$name dead — spawning (fail #$fails)"
    fi
    # </dev/null: children must not consume the conf fd this loop reads.
    # 8>&- 9>&-: children must NOT inherit ~/.svc-daemon.lock (fd 8) or
    # ~/.bashrc start-all.lock (fd 9), otherwise flock tests report the
    # daemon alive after svc.sh dies.
    nohup bash -c "$cmd" </dev/null >>"$STATE_DIR/$name.log" 2>&1 8>&- 9>&- &
    return 0
}

# ---------- health probes (every HEALTH_EVERY s) ----------
health_tick() { # name check health
    local name="$1" check="$2" health="$3"
    [ "$health" = "-" ] && return 0
    case "$check" in pgrep:*) ;; *) return 0 ;; esac   # tcp: no kill pattern
    alive "$check" || return 0                        # skip unstarted/skipped leaves
    local code n
    code=$(curl -s -m 8 -o /dev/null -w '%{http_code}' "$health" 2>/dev/null || echo 000)
    if [ "$code" = "200" ]; then
        sw "$name" hf 0
        return 0
    fi
    n=$(( $(sf "$name" hf 0) + 1 ))
    sw "$name" hf "$n"
    if [ "$n" -ge "$HEALTH_FAILS_MAX" ]; then
        log "$name health $n x non-200 (last=$code) — restarting via kill"
        sw "$name" hf 0
        kill_check "$check"
    fi
    return 0
}

# ---------- main loop ----------
main() {
    local tick=0 name check req cmd health
    while :; do
        tick=$((tick + 1))
        if [ ! -f "$CONF" ]; then
            log "WARN: $CONF missing — nothing supervised"
            sleep "$TICK"
            continue
        fi
        # conf is re-read every tick: add/remove/edit lines live.
        # IFS=TAB read: fields may contain spaces but never tabs.
        while IFS=$'\t' read -r name check req cmd health; do
            # name must be a plain token — skips blanks, comments (col-0
            # or indented), and malformed lines.
            case "$name" in ''|*[!A-Za-z0-9._-]*) continue ;; esac
            [ -z "$check" ] && continue
            [ -z "$cmd" ] && continue
            req="${req:--}"
            health="${health:--}"
            svc_tick "$name" "$check" "$req" "$cmd" "$health"
            if [ $((tick % (HEALTH_EVERY / TICK))) -eq 0 ]; then
                health_tick "$name" "$check" "$health"
            fi
        done < "$CONF"
        sleep "$TICK"
    done
}

main "$@"
