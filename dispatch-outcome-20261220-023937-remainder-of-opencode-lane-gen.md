# dispatch-outcome — opencode-lane-generalize-staged-dispatch-91f093 spec-gap remainder (OPS-2801 probe)

## What this dispatch covered

The spec-gap card carried exactly one uncovered item: the parent
card's done-condition, which the earlier dispatch declared `partial`
because only code-level + unit-test proof existed at the time
(con01 end-to-end was blocked on its S3 promotion). Per the parent
spec, "idc02 remains the live proof host throughout" — and since that
dispatch merged (~00:30), live proof has accumulated on BOTH pool
members. This dispatch verified it live and closed the gap. No code
changes were needed — earlier phases are already merged.

## Live evidence gathered (2026-12-20 ~02:40–02:50, host idc02)

Claim side — pool host with OPENCODE_LANES=1 + opencode + admitting
stage claims staged cards without manual routing:

- idc02 `~/.local/bin/runner-agent` sha256 == merged
  `scripts/board/runner-agent.py` (d45fff41…, refreshed 01:01
  post-merge); `OPENCODE_LANES=1` via
  `runner-agent.service.d/jev-lane.conf`; opencode v2.4.5;
  `~/.local/state/opencode-lane/stage.json` = S3.
- Post-merge automatic claims of executor=opencode staged cards
  (runner-agent journal + card comms): opencode-pilot-20261220-probe
  (00:58, 01:29), -probe2 (01:31, 01:36), -ssot (01:35, 01:39),
  -dryrun2 (01:37, 02:19, 02:24) — each "claimed + started
  devin-task-… (dispatch executor=opencode profile=…)". These ran the
  NEW claim-time lane_gate.admit probe inside `_claimable`.

Below-stage defer side — pool member below the admitting stage
defers cleanly, no attempt burned:

- con01 `~/.local/bin/runner-agent` sha256 == merged code;
  `opencode-lane.conf` drop-in present; lane stage.json = S1
  (supervised). S3 promotion still backlog on
  `opencode-lane-promote-con01-lane-stage-s-f4f0d3`.
- Created probe card `opencode-lane-pool-defer-probe-con01`
  (OPS-2801): author-staged ops-readonly lane_envelope,
  `action.target_host=con01`, queued 02:44 via board-api. At 02:45
  con01's runner-agent posted "con01 defers: staged lane_envelope
  cannot be admitted by this host's lane right now
  (supervised_required:stage admits supervised runs only
  (unattended:false)) — … no attempt burned". Card stayed
  `status: queued`, `attempts` unset, `runner` unset — zero attempts
  burned. idc02 declined on the target_host pin; non-pool hosts
  decline at the unchanged OPENCODE_LANES=0 / foreign-pin gates
  (live-proven historically, e.g. mn01 defer notes 2026-12-13).
- Probe card retired to archive at 02:47 after evidence capture —
  it must never run (con01 admits only after S3 promotion, which is
  the sibling card's scope).

Unit re-verification in this worktree (merged HEAD):
`pytest tests/board/test_lane_envelope_staging.py
tests/board/test_lane_routing_consistency.py` — 80 passed; lane
subset (executor_contract staged/opencode, runner_agent_lane,
lane_gate, opencode_profiles) — 152 passed with OPENCODE_LANES
unset. One lane_gate env-gate test fails only when the caller's
shell exports OPENCODE_LANES=1 — environmental, not a regression.

## Result

Done-condition now met with live proof on both pool members:
admitting pool host (idc02) claims staged cards automatically;
below-stage pool member (con01@S1) defers via the claim-time admit
probe with no attempt burned; non-pool hosts defer at the
capability/pin gates. Deliverables: updated trail doc
`docs/ssot/jobs/ops/2026-12-20-opencode-lane-pool.yml`
(`live_verification:` section) + this outcome doc. Probe card
OPS-2801 archived (comms retain the defer evidence).

## How to verify

- `GET /card/opencode-pool-defer-probe-con01` → archived card comms
  show the 02:45 con01 defer note; action.attempts absent.
- `GET /card/opencode-pilot-20261220-probe2` (and -ssot, -dryrun2)
  comms show idc02 claims/starts post-merge.
- `ssh idc02 'sha256sum ~/.local/bin/runner-agent'` ==
  `sha256sum scripts/board/runner-agent.py`; same on con01.
- `pytest tests/board/test_lane_envelope_staging.py
  tests/board/test_lane_routing_consistency.py` — 80 passed.

spec_coverage:
  - item: "Done-condition: pool host with OPENCODE_LANES=1 + opencode + admitting stage claims staged card; non-pool/below-stage defer cleanly"
    status: done
    note: "live proof both sides: idc02 (S3) auto-claimed 4 staged executor=opencode cards post-merge on merged runner-agent; con01 (S1 supervised, OPENCODE_LANES=1, merged runner-agent) deferred OPS-2801 probe at claim with supervised_required, attempts unset — evidence in card comms + docs/ssot/jobs/ops/2026-12-20-opencode-lane-pool.yml live_verification"
  - item: "Trail doc docs/ssot/jobs/<domain>/<date>-<slug>.yml or reports/"
    status: done
    note: "docs/ssot/jobs/ops/2026-12-20-opencode-lane-pool.yml — live_verification section appended with claim/defer evidence"

lessons:
  - "A spec-gap 'done-condition' item can be closed by live evidence gathered after the code merge — check board comms + runner-agent journal on the pool hosts before re-implementing anything."
  - "Author-staged probe cards (POST /card with action.lane_envelope + action.target_host=<pool member>) are a cheap way to exercise the per-host admit probe live: pin to the below-stage host so the admitting host declines on the pin and only the target evaluates admission."
  - "Retire probe cards via POST /action {do:retire} as soon as evidence lands — a queued staged card on a host that later promotes would otherwise run for real."
  - "OPENCODE_LANES leaks into dispatch task env: lane_gate env-gate tests fail if the shell exports it — run pytest with env -u OPENCODE_LANES."
