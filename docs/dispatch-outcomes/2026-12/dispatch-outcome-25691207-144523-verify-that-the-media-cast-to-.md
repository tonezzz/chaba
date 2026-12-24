# Dispatch outcome — nesttools-bypass-media-cast-to-screen (attempt 2)

## Verdict: no-op — work already merged and verified by attempt 1

Attempt 1 (dispatch 25691207-135049) completed the card's deliverable and
merge-sweep auto-closed the card at 2026-12-07 14:19 with
`verified: true`. This attempt-2 dispatch was spawned against an
already-done card; there was nothing left to change.

## Evidence

- Card state on board-api: `column: done`, `action.status: done`,
  `action.verified: true`, `auto_close.by: merge-sweep` at 14:19.
- Deliverable commit `25d3151a88f`
  (`nesttools-parity: relabel media.cast_to_screen confirmed->mixed (SEC-1986)`)
  is an ancestor of this worktree's HEAD via dispatch merge `4ca6c49a`
  (PR https://github.com/tonezzz/chaba/pull/339, auto-merged to
  origin/master at 14:19 after the test gate passed).
- Files in that commit:
  - `docs/ssot/infrastructure/ssot.tools.yml` — registry row relabeled
    `confirmed` → `mixed` (same reconcile precedent as `ha.control_entity`).
  - `evals/nesttools-parity/fixtures.yml` — fixture expect updated to
    `gate -> handled`.
  - `scripts/nesttools/parity-scorecard.py` — small scoring tweak.
  - `docs/reports/nesttools-cast-to-screen-gate-verify-2026-12-07.txt` —
    test log.
  - `docs/ssot/jobs/security/2026-12-07-cast-to-screen-policy-relabel.yml` —
    job trail.
- Test log content: live probes against both environments —
  - `ada-voice` (unit port 8002, `ada-ha-tony.env`):
    `cast_to_screen` nav/list/confirmed calls all returned
    `judge(handled): pass` (unreachable-URL error is the correct
    handled path; later calls hit the auth circuit-breaker, also judged
    handled).
  - `ada-dev` (tony-omen bind 100.75.102.88, port 8005, `ada-dev.env`):
    same three probes, all `judge(handled): pass`, `status=ok`.
- Prior run's gate-semantics finding (recorded in the job trail):
  `cast_to_screen` ∈ CONTROL_TOOLS ⊆ SECONDARY_BLOCKED_TOOLS —
  secondary speakers are hard-blocked; `CAPTURE_CONFIRMED` only gates
  `action=uplink` on secondary turns; the confirmed=true path is
  rate-limited by design on owner/API turns. No cast_to_screen path
  requires `confirmed=true`, so the catalog label `confirmed` was wrong
  — the registry was corrected, not the gate.

## How to verify

- `git merge-base --is-ancestor 25d3151a88f HEAD` → true in this worktree.
- `curl -s https://idc03.taila0626a.ts.net:10000/cards` → card
  `nesttools-bypass-media-cast-to-screen` shows `column: done`,
  `verified: true`.
- Read `docs/reports/nesttools-cast-to-screen-gate-verify-2026-12-07.txt`
  for the per-lane probe log.

## Commits this session

None — zero-commit no-op; `no-op:` marker posted to card comms.

lessons:
- Dispatch can re-fire on a card that merge-sweep already auto-closed
  verified — check the card's `column`/`action.verified` via board-api
  BEFORE starting work; a `done`+`verified` card means post `no-op:` and
  stop.
- board-api `/comment` can return `board write lock saturated — retry`
  (retry_after_s: 5); retry with a short sleep rather than treating it
  as failure.
