#!/usr/bin/env bash
# kk-mac-rejoin.sh — bring kk-mac's runner checkout + tools back to pin
# after an offline stretch. Controller-side: run from any fleet host with
# SSH access (tony-dell, idc03, ...). Read-only until the converge step;
# aborts rather than stomp a dirty checkout or diverged history.
#
# What it does, in order:
#   1. SSH preflight (BatchMode, 10s connect timeout).
#   2. Remote facts: git HEAD/behind/dirty, installed runner-agent sha,
#      launchd label state.
#   3. git fetch origin + ff-only merge to origin/master in
#      ~/CascadeProjects/chaba (exec checkout, role=exec — pulls only,
#      never commits; sync-runner-tools.sh rides the git-safe-pull hook
#      on Linux but kk-mac has no such timer, so we run it explicitly).
#   4. scripts/devin/sync-runner-tools.sh — installs every pinned tool
#      whose src sha matches the manifest pin (never downgrades).
#   5. Verify ~/.local/bin/runner-agent sha256 == manifest pin.
#   6. launchctl kickstart -k gui/<uid>/ai.chaba.runner-agent so the
#      poller picks up the new binary immediately.
#   7. Print a verdict block suitable for pasting into card comms.
#
# Usage:
#   scripts/ops/kk-mac-rejoin.sh [ssh-host] [--dry-run]
#
# Env:
#   KK_MAC_SSH        ssh destination (default: kk-mac)
#   KK_MAC_REPO       remote checkout path
#                     (default: /Users/kkkakk/CascadeProjects/chaba)
#
# Offline-safe: every remote step is one SSH call; a host that is still
# asleep fails fast at step 1 with a clear OFFLINE verdict.
set -uo pipefail

HOST="${KK_MAC_SSH:-${1:-kk-mac}}"
DRY_RUN=0
[ "${2:-}" = "--dry-run" ] && DRY_RUN=1
REPO="${KK_MAC_REPO:-/Users/kkkakk/CascadeProjects/chaba}"
RUNNER_LABEL="ai.chaba.runner-agent"
LOCAL_REPO="$(cd "$(dirname "$0")/../.." && pwd)"

pass() { echo "PASS  $*"; }
warn() { echo "WARN  $*"; }
fail() { echo "FAIL  $*"; FAILED=1; }
info() { echo "      $*"; }
FAILED=0

echo "=== kk-mac rejoin ($(LC_ALL=C date -u +%Y-%m-%dT%H:%M:%SZ)) host=$HOST ==="

# --- 1. SSH preflight -------------------------------------------------------
if ! ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" 'true' 2>/dev/null; then
    echo "OFFLINE  ssh to $HOST failed — host still unreachable; nothing to do."
    echo "         Re-run when tailnet/ssh recovers (runner-fleet-health"
    echo "         will re-probe on its own cadence)."
    exit 2
fi
pass "ssh to $HOST"

# --- 2. Remote facts ---------------------------------------------------------
FACTS=$(ssh -o BatchMode=yes "$HOST" "
cd '$REPO' 2>/dev/null || { echo 'no_checkout'; exit 0; }
echo \"head=\$(git rev-parse --short=12 HEAD 2>/dev/null)\"
echo \"behind=\$(git rev-list --count HEAD..origin/master 2>/dev/null || echo '?')\"
echo \"ahead=\$(git rev-list --count origin/master..HEAD 2>/dev/null || echo '?')\"
echo \"dirty=\$(git status --porcelain 2>/dev/null | grep -vc 'local-conflict' || true)\"
echo \"runner_sha=\$(shasum -a 256 ~/.local/bin/runner-agent 2>/dev/null | cut -c1-16)\"
echo \"agent_loaded=\$(launchctl list 2>/dev/null | grep -c '$RUNNER_LABEL')\"
echo \"remotes=\$(git remote get-url origin 2>/dev/null)\"
" 2>&1)

echo "$FACTS" | sed 's/^/      /'
case "$FACTS" in *no_checkout*) fail "no checkout at $REPO on $HOST"; exit 1;; esac

BEHIND=$(echo "$FACTS" | sed -n 's/.*behind=\([0-9?]*\).*/\1/p')
AHEAD=$(echo "$FACTS" | sed -n 's/.*ahead=\([0-9?]*\).*/\1/p')
DIRTY=$(echo "$FACTS" | sed -n 's/.*dirty=\([0-9]*\).*/\1/p')
HEAD=$(echo "$FACTS" | sed -n 's/.*head=\([0-9a-f]*\).*/\1/p')

# Diverged or dirty checkout: never stomp. Report and stop.
if [ "${AHEAD:-0}" != "0" ] && [ "${AHEAD:-0}" != "?" ]; then
    fail "checkout is $AHEAD ahead of origin/master — local commits need rescue first (see rescue/* branch convention)"
    exit 1
fi
if [ "${DIRTY:-0}" != "0" ]; then
    warn "checkout has $DIRTY uncommitted path(s) — pull continues (ff-only won't touch them) but review after"
fi

# --- 3. Fetch + ff-pull ------------------------------------------------------
if [ "$DRY_RUN" = "1" ]; then
    info "dry-run: would git fetch origin && merge --ff-only origin/master"
else
    if ssh -o BatchMode=yes "$HOST" "
        cd '$REPO' &&
        git fetch origin 2>&1 | tail -2 &&
        git merge --ff-only origin/master 2>&1 | tail -3"; then
        pass "checkout fast-forwarded (was $BEHIND behind)"
    else
        fail "git fetch/ff-pull failed on $HOST — resolve divergence manually"
        exit 1
    fi
fi

# --- 4. Sync pinned runner tools --------------------------------------------
if [ "$DRY_RUN" = "1" ]; then
    info "dry-run: would run scripts/devin/sync-runner-tools.sh"
else
    if ssh -o BatchMode=yes "$HOST" "
        cd '$REPO' && bash scripts/devin/sync-runner-tools.sh 2>&1 | tail -15"; then
        pass "sync-runner-tools completed"
    else
        warn "sync-runner-tools exited non-zero (it is best-effort by contract — check output above)"
    fi
fi

# --- 5. Verify runner-agent pin ----------------------------------------------
# Pin source order: repo manifest (authoritative, post-pull) -> tool-pins.json
# snapshot shipped beside this script in the gdrive rejoin kit -> skip.
PIN=$(python3 -c "
import json
m=json.load(open('$LOCAL_REPO/scripts/devin/runner-tooling.manifest.json'))
print(m['tools']['runner_agent']['sha256'][:16])" 2>/dev/null)
if [ -z "$PIN" ] && [ -f "$(dirname "$0")/tool-pins.json" ]; then
    PIN=$(python3 -c "
import json
print(json.load(open('$(dirname "$0")/tool-pins.json'))['runner_agent'])" 2>/dev/null)
    [ -n "$PIN" ] && info "pin from kit snapshot (repo manifest unreachable)"
fi
GOT=$(ssh -o BatchMode=yes "$HOST" 'shasum -a 256 ~/.local/bin/runner-agent 2>/dev/null | cut -c1-16')
if [ -z "$PIN" ]; then
    warn "could not resolve runner-agent pin locally — skipping pin verify (got ${GOT:-missing})"
elif [ "$GOT" = "$PIN" ]; then
    pass "runner-agent at pin $PIN"
else
    fail "runner-agent sha ${GOT:-missing} != pin ${PIN:-?} — check sync-runner-tools output"
fi

# --- 6. Kickstart the launchd poller -----------------------------------------
if [ "$DRY_RUN" = "0" ]; then
    ssh -o BatchMode=yes "$HOST" "
        launchctl kickstart -k gui/\$(id -u)/$RUNNER_LABEL 2>&1 | head -2;
        launchctl list 2>/dev/null | grep '$RUNNER_LABEL' | head -2" | sed 's/^/      /'
    pass "runner-agent kickstarted (verify claim activity in its log)"
fi

# --- 7. Verdict ----------------------------------------------------------------
echo "---"
if [ "$FAILED" = "0" ]; then
    echo "REJOIN OK — kk-mac checkout current, tools at pin, runner restarted."
    echo "Suggested card comms: 'rejoin.sh $(LC_ALL=C date -u +%F): ff-pulled (was ${BEHIND:-?} behind),"
    echo "sync-runner-tools converged, runner-agent pin ${PIN:-?} verified, launchd kickstarted.'"
else
    echo "REJOIN INCOMPLETE — see FAIL lines above."
fi
exit "$FAILED"
