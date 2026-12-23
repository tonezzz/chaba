#!/usr/bin/env bash
# kk-mac-ollama-upgrade.sh — upgrade the adanest ollama LaunchDaemon on
# kk-mac (KK's Mac Studio, Mac16,9 M4 Max 36GB) to >=0.40.17 so the MLX
# engine auto-picks 1/2/4/8 parallel slots from free memory.
#
# Card: kkmac-ollama-04017-upgrade (OPS-1750)
# Runbook base: scripts/ops/kk-mac-onboard.sh (same host, same plist)
#
# Runs ON kk-mac as an admin user (kkkakk). The `restart` step needs KK's
# sudo — that is the one gate this script cannot remove.
#
# Usage:
#   bash kk-mac-ollama-upgrade.sh [step ...]        # default: preflight upgrade verify
#   bash kk-mac-ollama-upgrade.sh restart           # kickstart only (post-brew)
#   ssh -t kkkakk@kk-mac 'bash -s' < kk-mac-ollama-upgrade.sh   # remote, sudo prompts
#
# Steps:
#   preflight   read-only: macOS/arch/model gate, brew+ollama present,
#               current version, plist env dump, free disk
#   upgrade     brew upgrade ollama (idempotent — no-op if current)
#   plist-env   read-only: show the EnvironmentVariables the daemon runs with
#   restart     sudo launchctl kickstart -k system/net.adanest.ollama
#               (falls back to bootstrap if the service is not loaded)
#   verify      poll the tailnet/LAN bind for /api/version >= 0.40.17
#   parallel-env OPTIONAL, gated: rewrite plist OLLAMA_NUM_PARALLEL
#               1 -> 4 (explicit env wins over MLX auto-pick on >=0.40.17;
#               keep 1 if kk-mac should stay single-slot for thermals).
#               Requires PARALLEL_ENV_APPROVED=1 + KK sudo.
#
# Env:
#   EXPECT_MODEL         expected hw.model (default Mac16,9)
#   PARALLEL_ENV_APPROVED=1  required for the parallel-env step
set -euo pipefail

BREW=/opt/homebrew/bin/brew
OLLAMA=/opt/homebrew/bin/ollama
PLIST_LABEL=net.adanest.ollama
PLIST_PATH=/Library/LaunchDaemons/${PLIST_LABEL}.plist
BIND="${OLLAMA_BIND:-0.0.0.0:11434}"
MIN_VERSION="0.40.17"
EXPECT_MODEL="${EXPECT_MODEL:-Mac16,9}"

say()  { printf '\n== %s\n' "$*"; }
ok()   { printf '   ok: %s\n' "$*"; }
warn() { printf '   WARN: %s\n' "$*" >&2; }
die()  { printf '   FAIL: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

version_ge() { # $1 >= $2 ? (dotted numeric compare)
    [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]
}

# ---------------------------------------------------------------------------
step_preflight() {
    say "preflight"
    [ "$(uname -s)" = Darwin ] || die "not macOS"
    [ "$(uname -m)" = arm64 ]  || die "not arm64"
    local model
    model="$(sysctl -n hw.model)"
    [ "$model" = "$EXPECT_MODEL" ] || die "hw.model=$model (expected $EXPECT_MODEL) — refusing to run on the wrong machine (EXPECT_MODEL='' to bypass)"
    sw_vers | head -2
    [ -x "$BREW" ]   || die "homebrew missing at $BREW"
    [ -x "$OLLAMA" ] || die "ollama missing at $OLLAMA"
    "$BREW" list --versions ollama 2>/dev/null || "$BREW" list ollama || true
    echo "installed: $("$OLLAMA" --version 2>/dev/null | head -1)"
    df -h / | tail -1
    echo "bind: ${BIND}  (plist OLLAMA_HOST)"
    ok "preflight complete"
}

# ---------------------------------------------------------------------------
step_upgrade() {
    say "upgrade (brew)"
    local before after
    before="$("$OLLAMA" --version 2>/dev/null | awk '{print $NF}' | tr -d 'v')"
    before="${before:-unknown}"
    echo "before: $before"
    "$BREW" update --quiet 2>/dev/null || warn "brew update failed (offline?) — continuing with local formula"
    if "$BREW" outdated --quiet ollama 2>/dev/null | grep -q .; then
        "$BREW" upgrade ollama
    elif "$BREW" list --versions ollama 2>/dev/null | grep -q ollama; then
        ok "ollama formula present and not outdated"
    else
        "$BREW" install ollama
    fi
    after="$("$OLLAMA" --version 2>/dev/null | awk '{print $NF}' | tr -d 'v')"
    after="${after:-unknown}"
    echo "after:  $after"
    version_ge "$after" "$MIN_VERSION" \
        || warn "version $after < $MIN_VERSION — MLX auto-parallel NOT enabled; investigate before restart"
    ok "upgrade step complete"
}

# ---------------------------------------------------------------------------
step_plist_env() {
    say "plist EnvironmentVariables (read-only)"
    [ -f "$PLIST_PATH" ] || die "$PLIST_PATH missing"
    plutil -extract EnvironmentVariables xml1 -o - "$PLIST_PATH" 2>/dev/null \
        | sed -n 's:.*<key>\(OLLAMA_[A-Z_]*\)</key>.*<string>\(.*\)</string>.*:\1=\2:p' \
        | sort -u || plutil -p "$PLIST_PATH" | grep -i ollama
    ok "plist env shown"
}

# ---------------------------------------------------------------------------
step_restart() {
    say "restart daemon (needs sudo)"
    if sudo launchctl print "system/${PLIST_LABEL}" >/dev/null 2>&1; then
        sudo launchctl kickstart -k "system/${PLIST_LABEL}"
    else
        sudo launchctl bootstrap system "$PLIST_PATH" \
          || sudo launchctl load -w "$PLIST_PATH"
    fi
    sleep 3
    ok "kickstart issued — verify step polls /api/version"
}

# ---------------------------------------------------------------------------
step_verify() {
    say "verify"
    local i v
    for i in $(seq 1 30); do
        v="$(curl -sf --max-time 5 "http://${BIND}/api/version" 2>/dev/null \
             | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
        [ -n "$v" ] && break
        sleep 2
    done
    [ -n "${v:-}" ] || die "ollama not answering on ${BIND} after 60s — check ${ADANEST_HOME:-/Users/adanest}/ollama.err"
    echo "version: $v"
    version_ge "$v" "$MIN_VERSION" \
        && ok ">= $MIN_VERSION — MLX auto-parallel eligible" \
        || warn "< $MIN_VERSION — upgrade did not take; check brew prefix vs plist OLLAMA path"
    curl -sf --max-time 5 "http://${BIND}/api/ps" | head -c 400; echo
    ok "verify complete"
}

# ---------------------------------------------------------------------------
step_parallel_env() {
    say "parallel-env (OPTIONAL — changes daemon env, needs sudo)"
    [ "${PARALLEL_ENV_APPROVED:-0}" = "1" ] \
        || die "set PARALLEL_ENV_APPROVED=1 — this rewrites the LaunchDaemon plist (KK decision: single-slot thermal safety vs MLX auto-parallel)"
    [ -f "$PLIST_PATH" ] || die "$PLIST_PATH missing"
    sudo cp -a "$PLIST_PATH" "${PLIST_PATH}.bak-$(date +%Y%m%d-%H%M%S)"
    # plist is XML; rewrite the NUM_PARALLEL string value 1 -> 4 via plutil.
    sudo plutil -replace EnvironmentVariables.OLLAMA_NUM_PARALLEL -string 4 "$PLIST_PATH"
    sudo chown root:wheel "$PLIST_PATH"; sudo chmod 644 "$PLIST_PATH"
    ok "OLLAMA_NUM_PARALLEL=4 written (backup beside plist) — run 'restart' then 'verify'"
}

# ---------------------------------------------------------------------------
main() {
    local steps=("$@")
    [ ${#steps[@]} -eq 0 ] && steps=(preflight upgrade verify)
    for s in "${steps[@]}"; do "step_${s//-/_}"; done
}

main "$@"
