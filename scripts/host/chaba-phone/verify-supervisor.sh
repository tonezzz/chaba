#!/data/data/com.termux/files/usr/bin/bash
# verify-supervisor.sh — OPS-3008 kill-matrix verification for the
# svc.sh / nest-agent.py supervisor hierarchy on chaba-phone.
#
# Card: chaba-phone-supervisor-reconcile(-spec-gap). Verifies the spec
# block: kill each leaf -> exactly one respawn by svc.sh; kill svc.sh ->
# nest-agent.py revives it via start-all.sh; kill nest-agent.py ->
# svc.sh revives it; no duplicate supervisors after a soak window.
#
# Runs ON the phone (Termux). SAFE TO RUN DETACHED — it kills sshd
# mid-run, which drops the launching ssh session; invoke via:
#
#   ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 \
#     'nohup bash ~/verify-supervisor.sh > ~/verify-supervisor.out 2>&1 &'
#
# then poll `tail ~/verify-supervisor.out` for VERIFY-DONE. Deployed to
# ~/verify-supervisor.sh by phone-node.yml deploy-stack.
#
# Checks are derived from ~/.chaba-services.conf (same liveness checks
# svc.sh uses), so the script tracks the live leaf table — leaves whose
# require-path is missing (e.g. cast-hls.on flag absent) are SKIPPED,
# matching svc.sh behaviour.

set -u
export PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
export HOME="${HOME:-/data/data/com.termux/files/home}"
export PATH="$PREFIX/bin:$PATH"

CONF="$HOME/.chaba-services.conf"
SVC_LOCK="$HOME/.svc-daemon.lock"
SVC_PIDFILE="$HOME/.svc-daemon.pid"
SVC_LOG="$HOME/svc.log"
OUT_MARK="VERIFY-DONE"

PASS=0; FAIL=0; SKIP=0
say()  { echo "$(date '+%H:%M:%S') $*"; }
pass() { PASS=$((PASS+1)); say "PASS  $*"; }
fail() { FAIL=$((FAIL+1)); say "FAIL  $*"; }
skip() { SKIP=$((SKIP+1)); say "SKIP  $*"; }

svc_daemon_alive() { # same flock probe as start-all.sh / nest-agent.py
    ! ( exec 9>>"$SVC_LOCK"; flock -n 9 ) 2>/dev/null
}

leaf_alive() { # <check-field> — mirror of svc.sh alive()
    case "$1" in
        tcp:*)
            local port="${1#tcp:}"
            timeout 5 bash -c "exec 3<>/dev/tcp/127.0.0.1/$port && head -c 4 <&3" 2>/dev/null | grep -q . ;;
        pgrep:*)
            local -a pats=(); IFS=',' read -ra pats <<< "${1#pgrep:}"
            local p; for p in "${pats[@]}"; do
                [ -n "$p" ] && pgrep -f "$p" >/dev/null 2>&1 && return 0
            done
            return 1 ;;
        *) return 1 ;;
    esac
}

leaf_count() { # <check-field> — count matching processes (pgrep only).
    # comma-OR alternatives: report the MAX per-alternative count — a
    # healthy opencode-proxy has 1 script + 1 socat (different patterns),
    # duplicates show as count>1 on ONE alternative.
    case "$1" in
        pgrep:*)
            local -a pats=(); IFS=',' read -ra pats <<< "${1#pgrep:}"
            local p n=0 c
            for p in "${pats[@]}"; do
                [ -n "$p" ] || continue
                c=$(pgrep -fc "$p" 2>/dev/null || echo 0)
                [ "$c" -gt "$n" ] && n=$c
            done
            echo "$n" ;;
        *) echo "?" ;;
    esac
}

kill_leaf() { # <name> <check> <cmd> — kill every process the check watches
    case "$2" in
        pgrep:*)
            local -a pats=(); IFS=',' read -ra pats <<< "${2#pgrep:}"
            local p; for p in "${pats[@]}"; do
                [ -n "$p" ] && pkill -f "$p" 2>/dev/null
            done ;;
        tcp:*)
            # sshd is the only tcp: leaf — kill listener (bin/sshd covers
            # usr/bin + sbin) and per-connection children (sshd: ...).
            pkill -f 'bin/sshd' 2>/dev/null
            pkill -f 'sshd: ' 2>/dev/null ;;
    esac
    return 0
}

req_missing() { # <require-path-field>
    local req="$1"
    case "$req" in
        -|'') return 1 ;;                      # always eligible
        '$HOME/'*) req="$HOME/${req#\$HOME/}" ;;
        '${HOME}/'*) req="$HOME/${req#\$\{HOME\}/}" ;;
    esac
    [ ! -e "$req" ]
}

# wait_alive <check> <seconds> — poll liveness; rc 0 when back
wait_alive() {
    local check="$1" budget="${2:-45}" i
    for ((i=0; i<budget; i+=3)); do
        leaf_alive "$check" && return 0
        sleep 3
    done
    return 1
}

# wait_gone <check> <seconds> — poll until liveness LOST (kill landed)
wait_gone() {
    local check="$1" budget="${2:-15}" i
    for ((i=0; i<budget; i+=2)); do
        leaf_alive "$check" || return 0
        sleep 2
    done
    return 1
}

svc_log_offset() { wc -l <"$SVC_LOG" 2>/dev/null || echo 0; }
svc_spawn_count() { # <name> <start-line> — 'spawning' lines for name since offset
    tail -n +"$2" "$SVC_LOG" 2>/dev/null | grep -c "$1 dead — spawning"
}

say "=== verify-supervisor.sh start $(date '+%F %T %z') ==="
say "host=$(hostname 2>/dev/null || echo termux) conf=$CONF"

[ -f "$CONF" ] || { fail "no $CONF — deploy-stack first"; echo "$OUT_MARK rc=1"; exit 1; }
svc_daemon_alive || { fail "svc.sh daemon not running at start"; echo "$OUT_MARK rc=1"; exit 1; }
pass "preflight: svc.sh daemon alive, conf present"

# ---------- Phase 1: kill each leaf -> svc.sh respawns exactly once ----
say "--- phase 1: leaf kill/restart matrix ---"
LEAVES=()
while IFS=$'\t' read -r name check req cmd health; do
    case "$name" in ''|*[!A-Za-z0-9._-]*) continue ;; esac
    [ -z "$check" ] && continue; [ -z "$cmd" ] && continue
    req="${req:--}"; health="${health:--}"
    if req_missing "$req"; then
        skip "$name (require-path missing — svc.sh skips it too)"
        continue
    fi
    LEAVES+=("$name|$check")
done < "$CONF"
say "eligible leaves: ${#LEAVES[@]}"

# Deterministic start: clear quick-fail/cooldown state for eligible
# leaves. Without this a leaf already in 300s cooldown (3 prior quick
# fails) would fail the respawn waits AND leave nest-agent dead when
# phase 2 needs it to revive svc.sh. Bounded: a genuinely crash-looping
# leaf re-earns its cooldown after 3 fails in-test.
STATE_DIR="$HOME/.svc-state"
for entry in "${LEAVES[@]}"; do
    name="${entry%%|*}"
    rm -f "$STATE_DIR/$name.fails" "$STATE_DIR/$name.cooldown" \
          "$STATE_DIR/$name.cdlog" 2>/dev/null
done
say "cleared fails/cooldown state for ${#LEAVES[@]} leaf(es)"

# Settle: give svc.sh up to ~90s to respawn any leaf that was dead or
# in cooldown (cleared above) so phase-1 tests start from all-alive.
say "settle: waiting for all eligible leaves alive (<=90s)"
for i in $(seq 1 30); do
    allup=1
    for entry in "${LEAVES[@]}"; do
        leaf_alive "${entry##*|}" || { allup=0; break; }
    done
    [ "$allup" = 1 ] && break
    sleep 3
done
[ "$allup" = 1 ] && pass "settle: all eligible leaves alive" \
                || fail "settle: some leaves still dead after 90s (see svc.log)"

for entry in "${LEAVES[@]}"; do
    name="${entry%%|*}"; check="${entry##*|}"
    # sshd last — killing it drops this ssh session (we are detached,
    # but keep ordering deterministic anyway).
    [ "$check" = "tcp:8022" ] && continue
    leaf_alive "$check" || { skip "$name (already dead pre-test)"; continue; }
    off=$(svc_log_offset)
    kill_leaf "$name" "$check"
    wait_gone "$check" 15 || { fail "$name: still alive 15s after kill"; continue; }
    if wait_alive "$check" 60; then
        n=$(leaf_count "$check")
        spawns=$(svc_spawn_count "$name" "$off")
        if [ "$n" = "1" ] && [ "$spawns" -ge 1 ]; then
            pass "$name respawned by svc.sh (procs=$n, spawn-lines=$spawns)"
        else
            fail "$name respawned but procs=$n spawn-lines=$spawns (want 1/1+)"
        fi
    else
        fail "$name: no respawn within 60s"
    fi
done

# sshd (tcp:8022) — last leaf; session already detached so drop is fine.
for entry in "${LEAVES[@]}"; do
    name="${entry%%|*}"; check="${entry##*|}"
    [ "$check" = "tcp:8022" ] || continue
    leaf_alive "$check" || { skip "$name (already dead pre-test)"; continue; }
    off=$(svc_log_offset)
    kill_leaf "$name" "$check"
    wait_gone "$check" 15 || { fail "$name: still alive 15s after kill"; continue; }
    if wait_alive "$check" 60; then
        spawns=$(svc_spawn_count "$name" "$off")
        [ "$spawns" -ge 1 ] && pass "$name (sshd) respawned — banner back (spawn-lines=$spawns)" \
                            || fail "$name (sshd) banner back but no svc.sh spawn line"
    else
        fail "$name (sshd): no banner within 60s"
    fi
done

# ---------- Phase 2: kill svc.sh -> nest-agent revives via start-all ----
say "--- phase 2: supervisor kill -> nest-agent last-resort revive ---"
# snapshot svc.log offset: a healthy revive must ADOPT live leaves, so
# the dead window must contain ZERO 'dead — spawning' lines (a pure
# adopt logs only 'supervisor start').
off2=$(svc_log_offset)

# NOTE: revive can land faster than the poll interval (a 2s-cadence
# last-resort check revived the test daemon in ~4s), so "a daemon is
# alive" alone cannot distinguish survived-kill from killed-then-
# revived — detect revival by PID CHANGE against the pre-kill set.
daemon_pids() { pgrep -f 'svc[.]sh' 2>/dev/null | sort -n | tr '\n' ' '; }
old_pids=$(daemon_pids)
old_set=" ${old_pids% } "   # " 123 456 " for substring membership tests
say "svc.sh daemon pids before kill:${old_pids:- none}"

if [ -z "${old_pids// /}" ]; then
    skip "phase 2: no svc.sh daemon running — nothing to kill/revive"
else
for p in $old_pids; do kill "$p" 2>/dev/null; done
revived=0
# ~150s budget: TERM defer <=10s + nest-agent 60s cadence + spawn.
for i in $(seq 1 50); do
    cur=$(daemon_pids)
    new_found=0
    for p in $cur; do
        case "$old_set" in *" $p "*) ;; *) new_found=1 ;; esac
    done
    [ "$new_found" = 1 ] && { revived=1; break; }
    sleep 3
done

if [ "$revived" = 1 ]; then
    dcount=$(pgrep -fc 'svc[.]sh' 2>/dev/null || echo 0)
    [ "$dcount" = "1" ] && pass "svc.sh revived by nest-agent->start-all (daemon procs=$dcount)" \
                        || fail "svc.sh revived but daemon procs=$dcount (want 1)"
    # adoption check: zero leaf 'spawning' lines in svc.log since the
    # kill => the new daemon adopted live leaves (no restart storm).
    respawned=$(tail -n +"$((off2 + 1))" "$SVC_LOG" 2>/dev/null \
        | grep -c "dead — spawning" || true)
    if [ "$respawned" = "0" ]; then
        pass "leaf adoption: no respawns logged across daemon restart (no storm)"
    else
        fail "leaf adoption: $respawned 'spawning' line(s) in svc.log during daemon dead window"
        tail -n +"$((off2 + 1))" "$SVC_LOG" 2>/dev/null | grep "spawning" | tail -5
    fi
else
    old_still=0
    for p in $old_pids; do kill -0 "$p" 2>/dev/null && old_still=1; done
    if [ "$old_still" = 1 ]; then
        fail "svc.sh kill ineffective — old daemon pid(s) still alive after 150s"
    else
        fail "svc.sh died but NOT revived within ~150s — nest-agent last-resort failed"
    fi
fi
fi

# ---------- Phase 3: nest-agent kill -> svc.sh respawns ---------------
say "--- phase 3: nest-agent kill -> svc.sh leaf respawn ---"
# 'nest-agent\.py' matches python3 AND files/usr/bin/python3 cmdlines,
# plus the transient `bash -c` wrapper — all are the same leaf.
na_alive() { pgrep -f 'nest-agent\.py' >/dev/null 2>&1; }
if na_alive; then
    pkill -f 'nest-agent\.py' 2>/dev/null
    # wait gone
    for i in $(seq 1 10); do na_alive || break; sleep 1; done
    if na_alive; then
        fail "nest-agent still alive 10s after kill"
    elif wait_alive 'pgrep:nest-agent\.py' 45; then
        pass "nest-agent respawned by svc.sh"
    else
        fail "nest-agent not respawned within 45s"
    fi
else
    skip "nest-agent not running pre-test"
fi

# ---------- Phase 4: soak — no duplicates after ~2min (12 ticks) ------
say "--- phase 4: soak 120s duplicate check ---"
sleep 120
dup=0
for entry in "${LEAVES[@]}"; do
    name="${entry%%|*}"; check="${entry##*|}"
    case "$check" in pgrep:*) ;; *) continue ;; esac
    n=$(leaf_count "$check")
    if [ "$n" != "1" ]; then fail "dup-check $name: procs=$n (want 1)"; dup=1; fi
done
[ "$dup" = 0 ] && pass "soak: every pgrep leaf exactly 1 instance after 120s"
# daemon count too
dcount=$(pgrep -fc 'svc[.]sh' 2>/dev/null || echo 0)
[ "$dcount" = "1" ] && pass "soak: exactly 1 svc.sh daemon" || fail "soak: svc.sh procs=$dcount"

say "=== RESULT pass=$PASS fail=$FAIL skip=$SKIP ==="
if [ "$FAIL" = 0 ]; then echo "$OUT_MARK rc=0"; else echo "$OUT_MARK rc=1"; fi
exit "$FAIL"
