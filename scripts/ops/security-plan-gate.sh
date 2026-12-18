#!/usr/bin/env bash
# security-plan-gate.sh — weekly unified secrets/security plan gate.
#
# Runs ansible/playbooks/security-plan.yml (phase 1 live catalog + phase 2
# declared-slot compliance) with BOTH fail-on-drift gates enabled, so the
# "single plan of control" is an actual gate instead of an on-demand run.
#
# Read-only on every target. Metadata only: no secret value is read or
# printed. Runs on the idc02 controller; the explicit ANSIBLE_CONFIG is
# required (delegated tasks need the vault password file from
# ansible/ansible.cfg).
#
# Exit codes: 0 clean; 2 ERROR drift or play failure; 4 unreachable host.
# Job: security-plan-gate (docs/ssot/infrastructure/ssot.jobs.yml).
set -uo pipefail

REPO="${CHABA_REPO:-$HOME/CascadeProjects/chaba}"
export ANSIBLE_CONFIG="$REPO/ansible/ansible.cfg"
cd "$REPO" || exit 1

exec ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/security-plan.yml \
  -e compliance_fail_on_drift=true \
  -e secrets_catalog_fail_on_drift=true "$@"
