#!/usr/bin/env bash
# stage-sync.sh — converge the ada-scenario-runner staged deploy copies
# under ~/.local/share/ada-scenario-runner/ with the repo checkout that
# just pulled.
#
# install.sh stages these copies on purpose — the weekly .service
# ExecStart lines and the smoke quadlet's ExecCondition exec them from
# ~/.local/share so a stale/divergent checkout can never break the
# suites. But nothing converged them when master moved: ac83c56's
# provider-gate fix sat undeployed ~1.5h on 2026-12-07 while the hourly
# smoke fail-looped, and the staged gate carried a --live-url divergence
# for 12 days before that (card ada-scenario-runner-staged-drift-auto-
# stage, OPS-2067). git-safe-pull.sh calls this at the end of every tick
# — the same self-heal hook as scripts/devin/sync-runner-tools.sh — so
# drift heals within one repo-sync cycle on idc03. install.sh invokes it
# with --force for the operator path (full install and --stage-only).
#
# Payload — repo-relative source | staged file name | optional flag.
# This list is the single manifest: install.sh stages through it and
# scripts/ops/scenario-runner-drift-check.py watches the same files.
#   stacks/services/ada-scenario-runner/scenario-suite-run.sh
#       weekly-suite wrapper (ExecStart of every ada-scenario-*.service)
#   scripts/ada/scenario-provider-gate.py
#       smoke quadlet ExecCondition gate; imports chaba_event.py from
#       the same staged dir (sys.path = script dir)
#   scripts/ada/chaba_event.py        optional — gate's chaba-event helper
#
# Runtime state in the same dir (gate-state.json, prod-allow-*
# sentinels) is NOT payload and is never touched. A
# $STAGED/stage-sync.disabled sentinel holds auto-sync off — the hold
# hatch for a deliberate staged hotfix; remove it to resume convergence.
#
# Auto mode (default — invoked by git-safe-pull's tail step):
#   * canonical checkout only — $REPO must resolve to
#     ~/CascadeProjects/chaba, the exec checkout the units reference.
#     The served writer checkout (chaba-tony-dell — may carry unpushed
#     work) and dispatch worktrees never feed the staged dir.
#   * provisioning evidence — ~/.local/share/ada-scenario-runner must
#     already exist (only idc03 runs this stack); never bootstrap it.
#   * per file: src missing -> skip (optional entries silently);
#     src dirty in the checkout -> skip (uncommitted edits must not
#     leak into the deploy copy); src fails its syntax check -> skip;
#     dest missing -> install; identical -> skip; differs -> install.
#     Repo wins on difference — the staged copy is a deploy artifact,
#     not a hotfix surface (the 12-day --live-url divergence was the
#     bug this card fixes). A newer installed copy is overwritten with
#     a WARN so a hand-edit leaves a journal trail.
#
# --force (install.sh): unconditional install of every payload source
# that exists — the operator path, same semantics install.sh's inline
# staging had. Exits non-zero when a required source is missing or an
# install fails; optional-source problems are tolerated.
#
# Caller contract: auto mode always exits 0 — a sync hiccup must never
# fail the pull.
#
# Env: ADA_SCENARIO_STAGE_SYNC=0   disable auto mode (host opt-out)
#
# Usage: stage-sync.sh [--force] [repo-dir]
#        repo-dir defaults to the checkout containing this script.

set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/../../.." 2>/dev/null && pwd)"
FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -*) echo "stage-sync: unknown flag $arg" >&2; exit 2 ;;
    *) REPO="$arg" ;;
  esac
done

STAGED="$HOME/.local/share/ada-scenario-runner"

say()  { echo "stage-sync: $*"; }
warn() { say "WARN: $*" >&2; }

# src-rel | staged-name | optional(1/empty)
PAYLOAD=(
  "stacks/services/ada-scenario-runner/scenario-suite-run.sh|scenario-suite-run.sh|"
  "scripts/ada/scenario-provider-gate.py|scenario-provider-gate.py|"
  "scripts/ada/chaba_event.py|chaba_event.py|1"
)

# src exists, is clean in the checkout, and parses — auto mode only.
_src_ok() {
  local src="$1" rel="$2" dirty
  [ -f "$src" ] || return 1
  if ! dirty="$(git -C "$REPO" status --porcelain -- "$rel" 2>/dev/null)"; then
    warn "$rel: git status failed — skipped"
    return 1
  fi
  if [ -n "$dirty" ]; then
    warn "$rel dirty in checkout — skipped (uncommitted edits must not leak into the deploy copy)"
    return 1
  fi
  case "$src" in
    *.py) python3 -c 'import sys;compile(open(sys.argv[1]).read(),sys.argv[1],"exec")' "$src" 2>/dev/null ;;
    *.sh) bash -n "$src" 2>/dev/null ;;
    *)    return 0 ;;
  esac || { warn "$rel fails syntax check — skipped"; return 1; }
  return 0
}

_sync_one_auto() {
  local rel="$1" name="$2" opt="$3"
  local src="$REPO/$rel" dest="$STAGED/$name"
  if [ ! -f "$src" ]; then
    [ -n "$opt" ] || warn "$rel missing from checkout — skipped"
    return 0
  fi
  _src_ok "$src" "$rel" || return 0
  if [ ! -e "$dest" ]; then
    install -m 0755 "$src" "$dest" \
      && say "installed $dest (was missing)" \
      || warn "install $dest failed"
    return 0
  fi
  cmp -s "$src" "$dest" && return 0
  if [ "$dest" -nt "$src" ]; then
    warn "$dest differs and is newer than the repo copy — overwriting anyway (possible hand-edit; repo is canonical, $STAGED/stage-sync.disabled holds auto-sync)"
  fi
  install -m 0755 "$src" "$dest" \
    && say "restaged $dest (drifted from repo)" \
    || warn "install $dest failed"
}

_sync_one_force() {
  local rel="$1" name="$2" opt="$3"
  local src="$REPO/$rel" dest="$STAGED/$name"
  # optional payload (chaba_event.py) is fully tolerated — missing
  # source or failed install never fails the operator path, matching
  # install.sh's historical `|| true`.
  if [ ! -f "$src" ]; then
    [ -n "$opt" ] && return 0
    warn "$rel missing — required payload source absent"
    return 1
  fi
  install -m 0755 "$src" "$dest" \
    || { [ -n "$opt" ] && return 0; warn "install $dest failed"; return 1; }
  say "staged $dest"
}

if [ "$FORCE" = 0 ]; then
  [ "${ADA_SCENARIO_STAGE_SYNC:-1}" = "0" ] && exit 0
  # Canonical-checkout guard — only the exec checkout the units
  # reference may feed ~/.local/share. The served writer
  # (chaba-tony-dell) pulls through the same git-safe-pull tail but can
  # carry unpushed work; dispatch worktrees run branch code.
  TOP="$(git -C "$REPO" rev-parse --show-toplevel 2>/dev/null || true)"
  [ "$TOP" = "$HOME/CascadeProjects/chaba" ] || exit 0
  # Provisioning evidence — the stack only exists where install.sh ran
  # (idc03 today); never bootstrap the dir on a plain checkout.
  [ -d "$STAGED" ] || exit 0
  [ -f "$STAGED/stage-sync.disabled" ] && {
    say "stage-sync.disabled present — auto-sync held"
    exit 0
  }
fi

mkdir -p "$STAGED"

rc=0
for entry in "${PAYLOAD[@]}"; do
  IFS='|' read -r rel name opt <<< "$entry"
  if [ "$FORCE" = 1 ]; then
    _sync_one_force "$rel" "$name" "$opt" || rc=1
  else
    _sync_one_auto "$rel" "$name" "$opt"
  fi
done
exit "$rc"
