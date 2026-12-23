# dispatch outcome — litellm-liveliness-watchdog (attempt 2)

## What changed

- `scripts/litellm/liveliness-watchdog.py` (new, ~270 lines) — probes
  `http://100.102.134.91:4000/health/liveliness` via `curl --max-time 10`.
  After 2 consecutive failures (~10min at the 5-min cadence) it creates or
  reopens the deduped board-api card `litellm-liveliness-alert` and comments
  probe detail; milestone comments at 6/12/24 failures; a RECOVERED comment
  closes the episode. State (`consecutive_failures`, `alerted`) lives in
  `~/.local/state/litellm-liveliness-watchdog/state.json` — the counter is
  the hook for any future gated auto-remediation. Exits 1 on probe failure
  so timer-sentinel/job-health-sweep see the unit failure too (same
  convention as podman-lock-watchdog). Board-api helpers copied from
  `scripts/ops/net-wedge-watchdog.py`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `litellm-liveliness-watchdog`: host idc03, `every: 5min`, `timeout: 2m`,
  systemd dispatch.
- `systemd/generated/idc03/litellm-liveliness-watchdog.{service,timer}` —
  rendered via `scripts/render-jobs.py --host idc03 --ids
  litellm-liveliness-watchdog` (OnBootSec=1min, OnUnitActiveSec=5min).
- `docs/ssot/jobs/infrastructure/2026-12-05-litellm-liveliness-watchdog.yml`
  — runbook: incident signature, alert policy, env overrides, verify steps,
  install steps, open decisions.

Commit `7cbccc7` on `dispatch/20261205-161822-add-a-small-timer-job-ssot-job`.

## Prior failure

Attempt 1 (mn01) died exit=137 (OOM kill) after ~8.6min wall — before it
wrote anything; this worktree started clean. This run kept memory flat:
no repo-wide greps over node_modules, no big reads.

## Decisions / gates

- Auto-remediation NOT implemented (per spec). Board request raised on the
  card: (a) card-only [recommended], (b) restart via unit-lifecycle after
  6 consecutive failures max 2/day, (c) after 3 failures max 2/day.
- Restart cadence: left on existing card
  `litellm-weekly-restart-cadence-to-reset-97c28b` (weekly, backlog/low);
  noted in the request that the watchdog now bounds detection regardless
  of wedge mechanism.
- NOT deployed/installed — install is `render-jobs.py --host idc03 --ids
  litellm-liveliness-watchdog --install` post-merge (documented in runbook).

## Verify

- `python3 scripts/litellm/liveliness-watchdog.py --check` / `--dry-run`
- live endpoint currently healthy: `curl -m10
  http://100.102.134.91:4000/health/liveliness` -> 200 (~0.4s from con01)
- failure path exercised against `http://127.0.0.1:9` with dead BOARD_API:
  state counter incremented, no card writes, rc=1
- `python3 scripts/render-jobs.py --check` -> OK 333 jobs, 8 hosts

lessons:
- exit=137 dispatch kills can leave zero artifacts — always `git status`
  the fresh worktree before assuming prior work exists to build on.
- A probe watchdog that exits nonzero on target-down doubles as a
  timer-sentinel signal; matches podman-lock-watchdog precedent, but means
  job-health-sweep will log consecutive failures during a real wedge —
  that is intended, not noise.
- board-api card dedupe pattern (ensure_card + comment + reopen-on-done)
  from net-wedge-watchdog.py is directly reusable for any "file a card on
  condition" job — copy the api/post/comment/card_state/ensure_card block.
