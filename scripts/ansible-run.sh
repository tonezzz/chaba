#!/usr/bin/env bash
# ansible-run.sh — canonical ansible entrypoint for agent/ad-hoc runs (OPS-1676).
#
# Pins ANSIBLE_CONFIG to this repo's ansible/ansible.cfg and runs from the
# ansible/ dir, so inventory, roles_path, vault_password_file and become
# defaults resolve identically no matter the caller's cwd or which
# ansible-core build is on PATH (workstations: pip 2.22 ~/.local/bin;
# tony-dell scheduled jobs: system 2.20 /usr/bin — floor enforced below).
#
# Usage:
#   scripts/ansible-run.sh playbooks/<pb>.yml [ansible-playbook args]   (default)
#   scripts/ansible-run.sh pb playbooks/<pb>.yml [args]                (explicit)
#   scripts/ansible-run.sh ad <host> [-m module -a args]              (ansible ad-hoc)
#   scripts/ansible-run.sh --bin <ansible-*> [args]                   (any ansible-* tool)
#
# Examples:
#   scripts/ansible-run.sh playbooks/fleet-health.yml --limit mn01
#   scripts/ansible-run.sh playbooks/wifi-profiles.yml -e wifi_apply=true --limit tony-omen
#   scripts/ansible-run.sh ad idc03 -m ping
#
# Run ledger (OPS-1680 phase C): every invocation appends one sanitized
# JSONL record (playbook, limit, apply flag, card_id, rc, duration — extra-var
# VALUES are never recorded) to ~/.local/state/chaba/ansible-runs.jsonl via
# scripts/ops/ansible-ledger.py; gated applies (apply var + card_id) also
# post a board-api comment to that card. Disable with ANSIBLE_LEDGER=off.
#
# ANSIBLE_RUN_TIMEOUT=<seconds> bounds the ansible run via timeout -k
# (TERM at N, KILL at N+30) — timeout(1) signals the whole process group,
# so ansible's forked workers die with it instead of orphaning. Opt-in
# for interactive/ad-hoc use; programmatic callers should impose their
# own group-kill timeout and NOT set this — a nested timeout() group
# escapes an outer group kill.
#
# Scheduled jobs are exempt by design: tony-dell's system ansible
# (/usr/bin/ansible-playbook, core 2.20) is the canonical controller for
# them — config-drift-audit.py already runs playbooks with cwd=ansible/.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ANSIBLE_DIR="$REPO/ansible"
MIN_ANSIBLE_CORE="2.20"
VAULT_PASSWORD_FILE="$HOME/.config/secrets/ansible-vault-password"

BIN="ansible-playbook"
if [[ "${1:-}" == "--bin" ]]; then
  BIN="${2:?--bin requires an ansible-* binary name}"
  shift 2
elif [[ "${1:-}" == "ad" || "${1:-}" == "adhoc" || "${1:-}" == "ansible" ]]; then
  BIN="ansible"; shift
elif [[ "${1:-}" == "pb" || "${1:-}" == "playbook" ]]; then
  shift
fi

command -v "$BIN" >/dev/null 2>&1 || {
  echo "ansible-run: '$BIN' not on PATH — install ansible-core or pick another controller" >&2
  exit 127
}

# Version floor — parse 'ansible-* [core X.Y.Z]' from --version.
ver="$("$BIN" --version 2>/dev/null | sed -n 's/.*core \([0-9][0-9.]*\).*/\1/p' | head -1)"
if [[ -z "$ver" ]]; then
  echo "ansible-run: could not parse ansible-core version from '$BIN --version'" >&2
  exit 1
fi
lowest="$(printf '%s\n%s\n' "$MIN_ANSIBLE_CORE" "$ver" | sort -V | head -1)"
if [[ "$lowest" != "$MIN_ANSIBLE_CORE" ]]; then
  echo "ansible-run: $BIN is ansible-core $ver — floor is $MIN_ANSIBLE_CORE" >&2
  exit 1
fi

[[ -f "$VAULT_PASSWORD_FILE" ]] || \
  echo "ansible-run: WARN $VAULT_PASSWORD_FILE missing — vault vars will not decrypt" >&2

export ANSIBLE_CONFIG="$ANSIBLE_DIR/ansible.cfg"
cd "$ANSIBLE_DIR"

# Run, capture rc + duration, ledger the run, preserve exit code.
# Ledger failure must never fail the ansible run it records.
start_s="$(date +%s)"
rc=0
if [[ -n "${ANSIBLE_RUN_TIMEOUT:-}" ]]; then
  [[ "$ANSIBLE_RUN_TIMEOUT" =~ ^[0-9]+$ ]] || {
    echo "ansible-run: ANSIBLE_RUN_TIMEOUT must be a positive integer" >&2
    exit 2
  }
  timeout -k 30 "$ANSIBLE_RUN_TIMEOUT" "$BIN" "$@" || rc=$?
else
  "$BIN" "$@" || rc=$?
fi
dur_s=$(( $(date +%s) - start_s ))
python3 "$REPO/scripts/ops/ansible-ledger.py" record \
  --bin "$BIN" --rc "$rc" --dur "$dur_s" --cwd "$ANSIBLE_DIR" -- "$@" \
  >/dev/null 2>&1 || true
exit "$rc"
