#!/usr/bin/env bash
# ansible-audit-board.sh — Phase-2 consolidated read-only fleet audits.
#
# Runs a repo-vs-repo inventory<->SSOT parity gate
# (scripts/ansible/ssot-inventory-parity.py, card
# ansible-ssot-parity-loader-gates), a ssot.jobs.yml->rendered-units
# drift gate (scripts/ops/jobs-render-drift.py, card
# jobs-render-drift-gate-wiring), an expected_services->owning-artifact
# coverage gate (scripts/ops/managed-coverage.py, card
# audit-managed-coverage-verify), and then the board-notified
# audit playbooks independently so one playbook's failure cannot skip
# the rest. 2026-12-04: a transient
# board-api 503 (write-lock saturation) inside verify-host-software
# aborted the hand-installed ExecStart chain and silently skipped
# audit-log-shipper / audit-mcp-verify / audit-worktrees for the day.
# The unit still exits non-zero when any playbook fails, so
# timer-sentinel / job-health alerting is preserved.
#
# 2026-12-07 (card nesttools-mcp-health-verdict): audit-mcp-verify was
# removed from this lane — its per-host verify-all-mcp-servers.py probe
# is now run BY scripts/mcp-inventory.py inside job mcp-fleet-report, so
# Reports:Fleet-MCP-Inventory is the single scheduled MCP-health verdict
# (drift + reachability + live-call). The playbook stays for manual /
# ad-hoc fleet probes and the canonical HA endpoint check; see
# ssot.mcp.yml fleet_observation.verdict_ownership.
#
# Canonical fleet-audit lane: ssot.jobs.yml job `ansible-audit-board`
# (idc02, daily 06:30 Asia/Bangkok). The staggered per-playbook timers
# OPS-1692 put on tony-dell probed the same playbooks a second time
# daily and were retired 2026-12-04. Dell keeps only its unique lanes:
# config-drift-audit, ansible-converge-check, ansible-ssh-mesh-verify,
# ansible-runner-tool-guard.
#
# Exit contract per playbook: ansible-playbook rc 0 = clean,
# rc 4 = unreachable-host tolerated (asleep laptops), anything else =
# failure. Script exits 1 if any playbook failed, else 0.
#
# Env: BOARD_API_BASE (default https://idc03.taila0626a.ts.net:10000),
#      ANSIBLE_PLAYBOOK (default: first ansible-playbook on PATH).

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ANSIBLE_DIR="$REPO_ROOT/ansible"
BOARD_API_BASE="${BOARD_API_BASE:-https://idc03.taila0626a.ts.net:10000}"
ANSIBLE_PLAYBOOK="${ANSIBLE_PLAYBOOK:-$(command -v ansible-playbook || true)}"

if [ -z "$ANSIBLE_PLAYBOOK" ] || [ ! -x "$ANSIBLE_PLAYBOOK" ]; then
  ANSIBLE_PLAYBOOK=/usr/bin/ansible-playbook
fi

PLAYBOOKS=(
  audit-stale-checkouts
  audit-runner-tools
  audit-fleet-services
  disk-headroom
  verify-host-software
  audit-log-shipper
  audit-worktrees
  memory-verify
  tool-versions-probe
  audit-aihub-bridge
  audit-container-env
  audit-vault-slots
  network-drift-audit
)

cd "$ANSIBLE_DIR" || exit 2

# Phase-0 parity gate (card ansible-ssot-parity-loader-gates): inventory <-
# >SSOT host/key-map drift check. Pure repo-vs-repo, no host probes; a
# nonzero rc marks the unit failed like a playbook failure but does not
# skip the audits.
parity_failed=0
echo "=== ansible-audit-board: ssot-inventory-parity start $(date -Is) ==="
/usr/bin/python3 "$REPO_ROOT/scripts/ansible/ssot-inventory-parity.py"
rc=$?
if [ "$rc" -ne 0 ]; then
  echo "=== ansible-audit-board: ssot-inventory-parity FAILED rc=$rc ==="
  parity_failed=1
else
  echo "=== ansible-audit-board: ssot-inventory-parity ok ==="
fi

# Phase-1 jobs-render drift gate (card jobs-render-drift-gate-wiring):
# ssot.jobs.yml -> systemd units. Repo side diffs committed
# systemd/generated/ + docs/ssot/generated/ catalogs against a fresh
# render; host side compares installed ~/.config/systemd/user unit bytes
# (read-only BatchMode ssh) and flags orphan rendered units. audit-
# fleet-services covers presence/active-state only — this gate covers
# content fidelity. Same failure contract as phase-0.
jobsrender_failed=0
echo "=== ansible-audit-board: jobs-render-drift start $(date -Is) ==="
/usr/bin/python3 "$REPO_ROOT/scripts/ops/jobs-render-drift.py"
rc=$?
if [ "$rc" -ne 0 ]; then
  echo "=== ansible-audit-board: jobs-render-drift FAILED rc=$rc ==="
  jobsrender_failed=1
else
  echo "=== ansible-audit-board: jobs-render-drift ok ==="
fi

# Phase-2 managed-coverage gate (card audit-managed-coverage-verify):
# every ssot.audit.hosts.yml expected_services entry must resolve to an
# owning artifact — a ssot.jobs.yml render, an ansible/files|systemd|
# templates|roles|stacks file referenced by playbooks, a playbook
# dest/path deploy target, or an explicit managed:false/unmanaged_reason
# marker. audit-fleet-services checks state only; this gate checks the
# unit is convergeable at all (the idc03 jevos.service gap). WARN-only
# by default — the unmanaged tail is real; --strict exists for the
# future flip. Same failure contract as phase-0/1 (nonzero only on
# FAIL, which requires --strict).
coverage_failed=0
echo "=== ansible-audit-board: managed-coverage start $(date -Is) ==="
/usr/bin/python3 "$REPO_ROOT/scripts/ops/managed-coverage.py"
rc=$?
if [ "$rc" -ne 0 ]; then
  echo "=== ansible-audit-board: managed-coverage FAILED rc=$rc ==="
  coverage_failed=1
else
  echo "=== ansible-audit-board: managed-coverage ok ==="
fi

# Phase-3 programs-catalog freshness gate (card program-catalog-surfaces):
# committed docs/ssot/generated/programs.yml must match fresh render.
programs_failed=0
echo "=== ansible-audit-board: programs-catalog-drift start $(date -Is) ==="
/usr/bin/python3 "$REPO_ROOT/scripts/render-programs-catalog.py" --check
rc=$?
if [ "$rc" -ne 0 ]; then
  echo "=== ansible-audit-board: programs-catalog-drift FAILED rc=$rc ==="
  programs_failed=1
else
  echo "=== ansible-audit-board: programs-catalog-drift ok ==="
fi

failed=$((parity_failed | jobsrender_failed | coverage_failed | programs_failed))
for pb in "${PLAYBOOKS[@]}"; do
  echo "=== ansible-audit-board: $pb start $(date -Is) ==="
  "$ANSIBLE_PLAYBOOK" "playbooks/$pb.yml" \
    -e board_notify=true -e "board_api_base=$BOARD_API_BASE"
  rc=$?
  if [ "$rc" -eq 4 ]; then
    echo "=== ansible-audit-board: $pb rc=4 unreachable tolerated ==="
  elif [ "$rc" -ne 0 ]; then
    echo "=== ansible-audit-board: $pb FAILED rc=$rc ==="
    failed=1
  else
    echo "=== ansible-audit-board: $pb ok ==="
  fi
done

if [ "$failed" -ne 0 ]; then
  echo "=== ansible-audit-board: one or more playbooks failed ==="
  exit 1
fi
echo "=== ansible-audit-board: all playbooks clean ==="
