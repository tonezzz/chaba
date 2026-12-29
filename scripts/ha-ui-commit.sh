#!/usr/bin/env bash
# ha-ui-commit.sh — commit + push the regenerated HA devices UI snapshot.
#
# Runs as ExecStart[1] of network-scan-tony.service AFTER
# network-scan.py --push rebuilds stacks/web/public/apps/ha/
# ssot.ui.ha.yml (oneshot chain: later ExecStart lines run only on
# predecessor success). Card
# ha-ssot-ui-ha-yml-regenerated-every-15m-54cb0b (OPS-3253) — Tony-
# approved option (c) 2026-12-25: strip volatile fields in
# build-ha-devices-ui.py (UI_DROP_KEYS) so the tracked file only diffs
# on real topology/status changes, then commit-cadence it. Before this
# the file had no commit path since the manual 26b8848fb29 rescue —
# origin/master stayed on the 2026-12-07 snapshot while the exec
# checkout regen sat perpetually dirty.
#
# Thin wrapper over scripts/lab-data-commit.sh — scope is strictly the
# one tracked UI file; the gitignored runtime SSOT
# (data/ssot/infrastructure/ssot.ha-devices.yml, which keeps
# last_seen/first_seen for the HA dossier) is untouched. LAB_COMMIT_PREFIX
# gives the commit a "ha ui:" message instead of "lab data:".
#
# Exit 0 when there is nothing to commit (no topology change since the
# last commit — the common case now that timestamps are stripped).
set -euo pipefail

exec env LAB_COMMIT_PREFIX="ha ui" \
    bash "$(dirname "$0")/lab-data-commit.sh" ha-devices-ui \
    stacks/web/public/apps/ha/ssot.ui.ha.yml
