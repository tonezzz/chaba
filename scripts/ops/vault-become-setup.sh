#!/usr/bin/env bash
# vault-become-setup.sh <host> — create the ansible become-password vault
# file for a host, with preflight checks. Run from ansible/ on a
# controller that has ~/.config/secrets/ansible-vault-password.
#
# What it does:
#   1. Preflight: ssh <host> 'passwd -S' — refuses to continue if the
#      account password is LOCKED (L status). A locked password can never
#      satisfy ansible_become_password (idc03 incident 2026-12-02: sudoers
#      flipped to password-required while the account was key-only+locked
#      -> full privilege lockout until panel recovery).
#   2. Prompts for the become password (no echo, never in argv/history).
#   3. Writes inventory/host_vars/<host>/vault-become.yml — or vault.yml
#      when the host dir has no vault.yml yet (matches mn01/omen/dell
#      convention; vault-become.yml is used when a secrets vault.yml
#      already exists, e.g. idc03's migrated secrets_vault).
#   4. Encrypts with the vault-id key from ansible.cfg.
#   5. Smoke-tests `ansible -b whoami`. NOTE: while NOPASSWD:ALL is still
#      active this passes even with a wrong password — the real test is
#      the first apply run after the sudoers flip.
#
# Usage:  ./scripts/ops/vault-become-setup.sh idc03
#         ./scripts/ops/vault-become-setup.sh con01
set -euo pipefail

HOST="${1:-}"
[ -n "$HOST" ] || { echo "usage: $0 <ansible-host>" >&2; exit 2; }
cd "$(dirname "$0")/../../ansible" || exit 2

INV="inventory/host_vars/$HOST"
mkdir -p "$INV"

echo "== preflight: password status on $HOST =="
PASSWD_S="$(ssh -o BatchMode=yes -o ConnectTimeout=8 "$HOST" 'passwd -S' 2>/dev/null | head -1 || true)"
if [ -z "$PASSWD_S" ]; then
  echo "WARN: could not read passwd -S on $HOST (ssh fail or unsupported) — continuing anyway" >&2
elif printf '%s' "$PASSWD_S" | grep -q ' L '; then
  echo "REFUSING: $PASSWD_S" >&2
  echo "Account password is LOCKED — ansible_become_password cannot work." >&2
  echo "Unlock first (needs root): ssh $HOST 'su -' then" >&2
  echo "  echo 'USER:<password>' | chpasswd    # or: passwd USER" >&2
  exit 1
else
  echo "  $PASSWD_S"
fi

# Pick filename: vault.yml unless a secrets vault.yml already exists.
if [ -f "$INV/vault.yml" ]; then
  VF="$INV/vault-become.yml"
else
  VF="$INV/vault.yml"
fi
echo "== vault file: $VF =="

read -r -s -p "become (sudo) password for $HOST: " PW
echo
[ -n "$PW" ] || { echo "empty password — aborting" >&2; exit 1; }

printf -- '---\nansible_become_password: %s\n' "$PW" > "$VF"
chmod 600 "$VF"
~/.local/bin/ansible-vault encrypt "$VF" --encrypt-vault-id default
unset PW

echo "== smoke test: ansible -b whoami on $HOST =="
if ansible "$HOST" -i inventory/hosts.yml -m command -a whoami -b 2>&1 | tail -3; then
  echo "OK: vault file created at $VF"
  echo "NOTE: if NOPASSWD is still active this test passes regardless —"
  echo "the authoritative check is the first *_apply run after the flip."
else
  echo "WARN: become smoke test failed — check the password before applying." >&2
  exit 1
fi
