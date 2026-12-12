#!/usr/bin/env bash
# dell-restic-check.sh — monthly read-only integrity check of every restic
# repo on the dell-backup drive (sdb1, mounted /dell-backup).
#
# Card: backup-verification-declare-dell-backup-67dda5 (follow-up to
# OPS-1788). Repos checked:
#   /dell-backup/restic                 (dell critical+home, restic-dell.env)
#   /dell-backup/restic-fleet/<host>    (per-host fleet repos, one env each)
#   /dell-backup/restic-fleet-gdrive-mirror/<host>
#     (g2s pull-mirrors of the remote hosts' gdrive-direct primaries —
#     card gdrive-dr-backup-tier split-by-geography; same env files)
#
# Each repo's RESTIC_PASSWORD comes from its own
# ~/.config/secrets/restic-*.env file — nothing is templated. Fleet env
# files carry sftp: RESTIC_REPOSITORY values (the writers' view); the check
# runs ON dell so it overrides RESTIC_REPOSITORY to the local path — same
# repo, no ssh loopback, no dependence on sshd being up.
#
# Read-only: `restic check` never writes repo data (it does take a normal
# lock briefly). Runs ionice -c3 nice -n10 so it yields to live workloads
# on the USB disk. All repos are attempted; exit 1 if any check fails so
# the rendered timer unit fails and timer-sentinel raises a timer-alert-*
# card. Log: ~/var/log/dell-restic-check.log
set -uo pipefail

LOG="$HOME/var/log/dell-restic-check.log"
mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

if ! mountpoint -q /dell-backup; then
  echo "FAIL: /dell-backup not mounted — cannot check repos"
  echo "=== $(date -Is) FAIL (not mounted) ==="
  exit 1
fi

SECRETS="$HOME/.config/secrets"
SUBSET="${RESTIC_CHECK_SUBSET:-10%}"

# env-file|local-repo-path — keep in sync with ~/.config/secrets/restic-*.env
REPOS=(
  "restic-dell.env|/dell-backup/restic"
  "restic-fleet-idc02.env|/dell-backup/restic-fleet/idc02"
  "restic-fleet-idc03.env|/dell-backup/restic-fleet/idc03"
  "restic-fleet-mn01.env|/dell-backup/restic-fleet/mn01"
  "restic-fleet-tony-macbook.env|/dell-backup/restic-fleet/tony-macbook"
  "restic-fleet-tony-omen.env|/dell-backup/restic-fleet/tony-omen"
  "restic-fleet-idc02.env|/dell-backup/restic-fleet-gdrive-mirror/idc02"
  "restic-fleet-idc03.env|/dell-backup/restic-fleet-gdrive-mirror/idc03"
  "restic-fleet-con01.env|/dell-backup/restic-fleet-gdrive-mirror/con01"
)

fails=0
for entry in "${REPOS[@]}"; do
  env_file="${entry%%|*}"
  repo="${entry##*|}"
  name="${repo#/dell-backup/}"
  echo "--- check $name ($repo) ---"
  if [ ! -f "$SECRETS/$env_file" ]; then
    echo "FAIL $name: missing $SECRETS/$env_file"
    fails=$((fails + 1))
    continue
  fi
  if [ ! -d "$repo" ]; then
    echo "FAIL $name: repo dir $repo missing"
    fails=$((fails + 1))
    continue
  fi
  # shellcheck disable=SC1090
  set -a; . "$SECRETS/$env_file"; set +a
  export RESTIC_REPOSITORY="$repo"
  if ionice -c3 nice -n10 restic check --read-data-subset="$SUBSET"; then
    echo "OK $name"
  else
    echo "FAIL $name: restic check rc=$?"
    fails=$((fails + 1))
  fi
  unset RESTIC_PASSWORD RESTIC_REPOSITORY
done

if [ "$fails" -gt 0 ]; then
  echo "=== $(date -Is) FAIL ($fails repo(s) failed) ==="
  exit 1
fi
echo "=== $(date -Is) done — all repos OK ==="
