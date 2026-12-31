#!/data/data/com.termux/files/usr/bin/bash
# start-all.sh — chaba-phone stack entrypoint (OPS-3008 reconcile).
#
# Boot chain (unchanged): ~/.termux/boot/00-start.sh -> start-all.sh
#   -> svc.sh (supervisor daemon) -> leaf services.
#
# Also invoked by: phone-watchdog ssh-recovery, nest-agent.py
# last-resort check, phone-cmd `restart`, and the ~/.bashrc flock-guarded
# hook (every interactive Termux session self-heals the stack).
#
# This script ONLY ensures the svc.sh supervisor daemon is running —
# svc.sh owns every leaf service (see ~/.chaba-services.conf). All
# restart paths serialize here under flock: concurrent invocations
# (boot + watchdog + bashrc + nest-agent can all fire at once) collapse
# to one daemon spawn, and svc.sh's own lock makes even a raced spawn
# harmless.
#
# Deployed as ~/start-all.sh; canonical copy in the chaba repo at
# scripts/host/chaba-phone/start-all.sh.

set -u

export PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
export HOME="${HOME:-/data/data/com.termux/files/home}"
export PATH="$PREFIX/bin:$PATH"

# Serialize ALL start-all.sh invocations. NOTE: ~/.bashrc's hook already
# flocks ~/start-all.lock on fd 9 and then execs this script — we must
# NOT flock that same file on a new fd (the inherited lock would deadlock
# us), so the internal lock is a separate file.
exec 8>>"$HOME/.start-all.flock"
if ! flock -w 60 8; then
    echo "start-all: lock wait timed out — another instance running" >&2
    exit 0
fi

# svc.sh daemon liveness = it holds ~/.svc-daemon.lock for life.
# flock -n succeeds only when NO daemon holds it.
svc_daemon_alive() {
    if ( exec 9>>"$HOME/.svc-daemon.lock"; flock -n 9 ) 2>/dev/null; then
        return 1   # lock free -> no daemon
    fi
    return 0       # lock held (or flock missing -> assume alive; svc.sh
                   # itself needs flock, so a missing flock means the
                   # daemon can't run anyway — but bashrc already
                   # depends on flock so it is always installed)
}

if svc_daemon_alive; then
    exit 0
fi

# Daemon missing — spawn it. nohup + </dev/null so it survives the
# invoking session (ssh/boot/bashrc) ending. Close lock fds 8/9 so
# neither svc.sh nor its leaves hold start-all locks open.
nohup bash "$HOME/svc.sh" </dev/null >>"$HOME/svc.log" 2>&1 8>&- 9>&- &
echo "start-all: spawned svc.sh supervisor (pid $!)"
exit 0
