# dispatch-outcome — timer-catalog batch-2 follow-up (2026-12-05)

Card: timer-catalog-batch-2-codify-remaining-5-153127
Branch: dispatch/20261205-152811-timer-catalog-batch-2-follow-u (commit 973ac02a459, not pushed)

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml`: +48 job entries codified
  verbatim from live `systemctl --user cat` — tony_omen 31, tony_dell 13,
  idc02 3, mn01 1. 331 jobs total; `render-jobs.py --check` OK.
- `scripts/render-jobs.py`: `timeout: infinity` -> `TimeoutStartSec=infinity`
  (live user units without TimeoutStartSec are infinite — user-manager
  default is infinity, not 90s; batches 1-3 capped, this batch preserves).
- `scripts/ops/timer-catalog-audit.py`: new ANSIBLE_MANAGED bucket
  (jevos-swap-reclaim, mddb-embed-probe — batch-1 exclusions confirmed),
  new MASKED bucket (wp-backup-pull on idc02), SCRIPT_INSTALLED +=
  ada-scenario-smoke + ada-bench-casting (stacks install.sh; smoke's
  service is podman-quadlet generated — never renderable).
- `docs/ssot/infrastructure/ssot.audit.hosts.yml`: +48 derived oneshot
  expected_services entries (timer census already had the .timer names).
- `systemd/generated/{tony_omen,tony_dell,idc02,mn01}/`: 96 new unit
  pairs rendered; opencode-models-verify.timer fixed on 5 hosts
  (unparseable `*:*:MM:00` -> `*-*-* *:MM:00`).
- `ansible/files/idc03/user-units/line-chat-timeline.path` (new) and
  `ansible/files/tony-omen/user-units/weaviate-embed-proxy.{socket,service}`
  (new) + wired into `ansible/playbooks/tony-omen-user-services.yml`.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-05-timer-catalog-batch-2-followup.yml`

## Installed on hosts (render-jobs --install via /tmp payload)

tony-omen 31 jobs, tony-dell 13, idc02 3, mn01 1 — all timers active with
sane next-elapse; ExecStart `>>` redirects and drop-ins verified.

## Result

`timer-catalog-audit.py --dry-run`: UNKNOWN 53 -> 1. Sole remainder
`devin-cli-summaries-prune.timer` (tony-omen) — known orphan owned by
card jobs-render-live-unit-drift-remediation; deliberately not
re-codified.

## Flags for Tony (in card comms)

1. opencode-models-verify on idc02/idc03 is DEAD live — manifest fixed
   but NOT re-installed there (reviving a probe-all-routes job can
   auto-toggle models = behavior change; needs a decision).
2. focus-dispatcher + focus-dispatcher-overnight run on tony-omen while
   SSOT names tony_dell canonical and overnight also runs on idc03 —
   possible intended dual-run or migration leftover; codified verbatim.
3. render-jobs expressiveness gaps (documented per-note): OnBootSec
   always renders 1min for every:-jobs; OnActiveSec/AccuracySec/
   RandomizedDelaySec not expressible.

## Verify

- `python3 scripts/render-jobs.py --check`
- `python3 scripts/ops/timer-catalog-audit.py --dry-run`
- On hosts: `systemctl --user list-timers` + `systemctl --user cat <unit>`

lessons:
- User-manager default TimeoutStartUSec is infinity, not 90s — check `systemctl --user show -p TimeoutStartUSec` before assuming a cap; render-jobs needed a timeout:infinity escape hatch to codify live state verbatim.
- render-jobs --install only writes locally — for remote hosts ship scripts/render-jobs.py + ssot.jobs.yml to /tmp preserving repo layout, then run --host <key> --ids <csv> --install over ssh.
- Duplicate job ids across hosts are precedented and safe: render_host filters by host AND id, so same-id jobs on different hosts (cam-wall-pull-vps, mddb-backup, focus-dispatcher-overnight) install correctly per host.
- OnCalendar values like `*:*:36:00` pass YAML/render but are unparseable by systemd — the timer silently never fires; `systemd-analyze verify` or `systemctl --user cat` + list-timers NEXT='-' catches it.
- ExecStartPost folds into exec[1] (oneshot later-ExecStart-runs-on-success = same contract); StandardOutput=append:<log> survives via systemd ExecStart `>>` redirection.
