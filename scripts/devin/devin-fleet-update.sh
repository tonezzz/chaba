#!/usr/bin/env bash
# devin-fleet-update — daily converge for the Devin CLI and Devin Desktop
# across the fleet. Runs on the ansible controller (tony_dell) via the
# `devin-fleet-update` job in ssot.jobs.yml.
#
# Scope: devin_cli_hosts (CLI self-update under a PTY) and
# devin_desktop_hosts (.deb upgrade via apt). Both playbooks carry their
# own preflight/post-verify gates AND block/rescue rollback — CLI rescue
# repoints _versions/current to the previous version dir, desktop rescue
# reinstalls snapshotted .debs with apt --allow-downgrades.
#
# Reachability: portable hosts sleep/off-net is normal, so each group is
# ping-probed first and the playbook runs --limit'd to reachable hosts —
# an unreachable laptop skips quietly instead of failing the job. A host
# that is reachable but fails verify+rollback still fails the run (that
# IS the alert).
#
# preflight_fail_fast=false: the generic load/mem gates are advisory for
# these small updates; the real protection is the playbook rollback. Gate
# results are still evaluated and printed in the preflight reports.
set -uo pipefail

say() { echo "devin-fleet-update: $*"; }

# ~/.local/bin first: ansible-playbook lives there on tony-dell, and a
# minimal systemd PATH may not include it even when ansible is installed.
export PATH="$HOME/.local/bin:$PATH"
if ! command -v ansible-playbook >/dev/null 2>&1; then
  say "SKIP: ansible-playbook not on PATH — fleet update needs ansible; run it from the controller (exit 0)"
  exit 0
fi
if ! command -v ansible >/dev/null 2>&1 || ! command -v ansible-inventory >/dev/null 2>&1; then
  say "FAIL: ansible-playbook present but ansible/ansible-inventory missing — broken ansible install"
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Tests and manual dry-runs can point at a scratch checkout; production
# always derives ROOT from this script's location.
ROOT="${DEVIN_UPDATE_ROOT:-$ROOT}"
ANS="$ROOT/ansible"
WORK="${TMPDIR:-/tmp}/devin-fleet-update-$$"
mkdir -p "$WORK" || exit 1
trap 'rm -rf "$WORK"' EXIT

cd "$ANS" || exit 1

# ansible.cfg points vault_password_file at ~/.config/secrets/ — absent on
# non-controllers Ansible fails immediately even for vault-free playbooks.
# Supply a dummy non-empty file when the real one is missing (same pattern
# as runner-tools-converge.sh).
if [ -z "${ANSIBLE_VAULT_PASSWORD_FILE:-}" ] \
  && [ ! -r "$HOME/.config/secrets/ansible-vault-password" ]; then
  printf '%s\n' 'unused-non-vault-host' > "$WORK/vault-dummy"
  chmod 600 "$WORK/vault-dummy"
  export ANSIBLE_VAULT_PASSWORD_FILE="$WORK/vault-dummy"
fi

# Probe reachability per group; build comma-separated --limit lists.
reachable() {
  ansible "$1" -m ping 2>/dev/null \
    | grep 'SUCCESS' | cut -d'|' -f1 | tr -d ' ' | paste -sd, -
}

CLI_UP="$(reachable devin_cli_hosts)"
DD_UP="$(reachable devin_desktop_hosts)"
say "reachable cli=[${CLI_UP:-none}] desktop=[${DD_UP:-none}]"

rc=0
if [ -n "$CLI_UP" ]; then
  ansible-playbook playbooks/devin-cli-update.yml \
    --limit "$CLI_UP" -e preflight_fail_fast=false || rc=1
else
  say "SKIP cli: no reachable devin_cli_hosts"
fi

if [ -n "$DD_UP" ]; then
  ansible-playbook playbooks/devin-desktop-update.yml \
    --limit "$DD_UP" -e preflight_fail_fast=false || rc=1
else
  say "SKIP desktop: no reachable devin_desktop_hosts"
fi

if [ "$rc" -eq 0 ]; then
  say "OK"
else
  say "FAIL: one or more playbooks reported failure (see journald/output above)"
fi
exit "$rc"
