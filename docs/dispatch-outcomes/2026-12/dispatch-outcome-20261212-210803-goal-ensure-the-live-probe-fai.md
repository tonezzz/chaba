# Dispatch outcome — mcp-tony-omen-live-probe-fail (2026-12-12 21:08)

## Result

no-op — the card's done-condition was already satisfied by the previous
dispatch attempt (dispatch/20261212-203157, merged to origin/master at
20:40 as 1b521a9a). This run was a manual Tony retry re-claim after the
verified work had already landed.

## What was found

- Prior run (executor=devin) root-caused the live-probe-fail finding on
  tony_omen: the failures were fixed earlier the same day under sibling
  cards OPS-2196 (DNS OPS-2188, mn01 quadlet conmon crash-loop ->
  LogDriver=journald OPS-2205, colab-mcp bare-script-name generator bug),
  with re-probe 22/22 in-scope servers OK.
- Durable log entry delivered:
  `docs/ssot/jobs/mcp-tools/2026-12-12-tony-omen-live-probe-fail-close.yml`
  (commit 3de6ca8, ancestor of this worktree's HEAD).
- `fleet_observation.finding_triage` in ssot.mcp.yml intentionally gets
  NO entry — convention is that resolved findings stay out of the
  live-findings map so a recurrence re-opens this card.
- Posted `no-op:` comms line to the card so merge-sweep's verified gate
  accepts the finish.

## How to verify

- `git merge-base --is-ancestor 3de6ca8 HEAD` -> true in this worktree.
- Card comms on board-api show the close-out summary + this run's no-op.
- The job doc above contains the full resolution/fleet-acknowledgement
  trail; card action.status should move to done/review via the
  dispatcher once this session's outcome is recorded.

## Commits

None — zero-commit finish is legitimate here; deliverable exists upstream.

lessons:
- A manual "retry requested" after verified work merged re-runs the whole dispatch; check card comms for a prior merged close-out before re-doing work — a `no-op:` comms line is the correct finish.
- finding_triage map is live-findings-only: do NOT add resolved findings (OPS-0035/36 convention) even when the card brief generically asks for state=carded.
