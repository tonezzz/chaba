# Dispatch outcome — ops-jev-lane-con01 (2026-12-19)

## What was found

The task was already complete before this dispatch ran. The 2026-12-15
fleet-check session that produced the card also applied the fix minutes
after capturing it: card comms show `ansible-run /tmp/con01-jev-lane.yml
limit=con01 apply=True rc=0` at 14:57 on 2026-12-15, and the drop-in
file's mtime is 14:56 that day. The card then went stale (stalled-claim
reaper moved it doing->backlog on 2026-12-18) and wave-58 re-queued it
on 2026-12-19 — so the work was verified, not redone.

## Verification (on con01 — the dispatch host itself, no SSH needed)

- `~/.config/systemd/user/runner-agent.service.d/jev-lane.conf` exists
  (0644, owner tony), contents exactly:
  ```
  [Service]
  Environment=JEV_LANE=1
  ```
  The `[Service]` header is present — the malformed-no-header gotcha
  from 2026-10-25 does not apply.
- `systemctl --user show runner-agent.service -p Environment` shows
  `JEV_LANE=1` merged alongside cap.conf (RUNNER_CAP=3,
  RUNNER_MAX_LOAD_PC=1.6) and the base unit env — daemon-reload state
  is current and the drop-in parses cleanly.
- `runner-agent.timer` is enabled + active, ~60s cadence; recent
  oneshot runs `Result=success` / `ExecMainStatus=0`.
- Consumer proof: this very dispatch (`devin-task-20261219-110530-
  fleet-check-2026-12-15-jev-lan`) was claimed by con01's runner-agent
  under JEV_LANE=1 — journal shows `ops-jev-lane-con01: claimed +
  started`.

## What changed in this worktree (repo trail only, no host mutation)

- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — con01
  `expected_services` gains a `runner-agent.service` entry
  (`type: oneshot`) recording JEV_LANE=1 via jev-lane.conf, mirroring
  the idc02 declaration. Declare-verify symmetry: if the drop-in is
  ever removed, the audit flags drift instead of silently losing lane
  classification.
- `docs/ssot/jobs/ops/2026-12-19-jev-lane-con01-verify.yml` — job trail
  with the finding, verification evidence, and rollback note.
- `dispatch-outcome-20261219-110530-fleet-check-2026-12-15-jev-lan.md` —
  this file.

## Result

Spec satisfied: JEV_LANE=1 is live on con01 runner-agent; it was the
last fleet host and now all runner/dispatch units carry lane
classification (pace option B). No host changes were needed; the only
deliverable is the SSOT declaration + trail so the state can't drift
unnoticed.

## How to verify

On con01: `cat ~/.config/systemd/user/runner-agent.service.d/jev-lane.conf`
and `systemctl --user show runner-agent.service -p Environment | tr ' ' '\n' | grep JEV_LANE`.
Fleet-wide: the other five hosts' jev-lane.conf drop-ins were verified
in the 2026-12-06 jevos-consumer-flip job; con01 now matches.

lessons:
- Dispatch ran ON con01 itself — `hostname` before assuming SSH; the
  "remote host" task was a local file check.
- Card comms already contained the apply evidence (`ansible-run ...
  apply=True rc=0`) — read card comms before re-doing fleet work; the
  card was stale-queued, not un-done.
- ssot.audit.hosts.yml uses literal `\u2014` escapes in many notes but
  also raw UTF-8 em-dashes — both parse; match surrounding style loosely.
- `type: oneshot` census entries in ssot.audit.hosts.yml check
  unit-file presence (not masked), not active state — safe way to
  declare timer-fired oneshots.
