#!/usr/bin/env bash
# Install ada-scenario-runner on the Ada host (idc03):
#   build image -> stage ~/.local/share copies -> install quadlets +
#   units -> daemon-reload -> arm timers.
# --stage-only refreshes ONLY the staged copies — no image rebuild, no
# unit re-arm. chaba-repo-sync's git-safe-pull tail already runs the
# guarded auto mode of stage-sync.sh every tick, so script-only repo
# changes reach ~/.local/share within one sync cycle; use this to force
# a restage now (card ada-scenario-runner-staged-drift-auto-stage).
# Schedule (all times local, Asia/Bangkok):
#   ada-scenario-smoke.timer      hourly :00 (self-skips when :8199 held;
#                                 ExecCondition provider gate fails fast on
#                                 quota-dead/paid-lane — zero billed sessions)
#   ada-spend-ledger.timer        daily 23:50 (CMS spend-ledger page +
#                                 post-smoke refresh via ExecStopPost)
#   ada-bench-casting.timer       daily 02:00 -> OnSuccess runs casting suite
#   ada-scenario-{research,cms,memory,reports,tools}.timer  Mon-Fri 05:55
#   ada-scenario-casting.timer    Sat 05:55
#   ada-embed-bench.timer         Sat 06:00
# Weekly suites queue behind the :8199 suite lock (ExecStartPre, <=30 min)
# instead of refusing — see card fix-scenario-schedule-collision.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

STAGE_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --stage-only) STAGE_ONLY=1 ;;
    *) echo "usage: $0 [--stage-only]" >&2; exit 2 ;;
  esac
done

if [ "$STAGE_ONLY" = 0 ]; then
  podman build -t localhost/ada-scenario-runner:latest "$HERE"
fi

# Wrapper + provider gate run self-contained from ~/.local/share (like
# log-shipper) — a stale/divergent repo checkout must never break the
# weekly suites. stage-sync.sh owns the payload manifest (also used by
# the git-safe-pull auto-sync hook and scenario-runner-drift-check.py);
# --force is the unconditional operator path.
bash "$HERE/stage-sync.sh" --force

if [ "$STAGE_ONLY" = 1 ]; then
  echo "staged only — image build + unit install skipped"
  exit 0
fi

mkdir -p ~/.config/containers/systemd ~/.config/systemd/user
cp "$HERE"/ada-scenario-*.container ~/.config/containers/systemd/
cp "$HERE"/ada-scenario-*.service "$HERE"/ada-scenario-*.timer \
   "$HERE"/ada-spend-ledger.service "$HERE"/ada-spend-ledger.timer \
   "$HERE"/ada-bench-casting.service "$HERE"/ada-bench-casting.timer \
   "$HERE"/ada-embed-bench.service "$HERE"/ada-embed-bench.timer \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now \
    ada-scenario-smoke.timer \
    ada-spend-ledger.timer \
    ada-scenario-research.timer \
    ada-scenario-cms.timer \
    ada-scenario-memory.timer \
    ada-scenario-reports.timer \
    ada-scenario-tools.timer \
    ada-scenario-casting.timer \
    ada-bench-casting.timer \
    ada-embed-bench.timer
echo "installed — timers: systemctl --user list-timers | grep -E 'scenario|bench'"
