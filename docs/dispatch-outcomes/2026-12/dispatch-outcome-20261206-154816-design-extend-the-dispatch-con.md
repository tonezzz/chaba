# Dispatch outcome — goal-driven-auto-closeout-pipeline (OPS-1893)

Session: devin-dispatch on mn01, worktree
`dispatch-wt-20261206-154816-design-extend-the-dispatch-con`,
branch `dispatch/20261206-154816-design-extend-the-dispatch-con`.
Commit `66f4619b0f5` — 15 files, +1546/-5. Not pushed (per dispatch
rails); merge-sweep/close-out owns the merge.

## What was built — all three phases

**Phase (a) — verify: schema + validation.**
`scripts/board/verify_contract.py` (new) is the single module for the
contract. `verify:` accepts two shapes: the legacy prose scalar
(untouched — still owned by lifecycle-check.py verify_gate +
board-invariants V1) and a structured block
`{checks: [{id, check}], deploy_hosts: [host-id]}` (bare checks list
accepted as shorthand). Checks reuse the `scripts/lib/goals.py`
grammar — extended with one new kind, `ssot-check <path> [has
<dotted.key>]` (YAML parses to a mapping; optional dotted key must
resolve non-null). board-api `do_create` validates the shape at the
write door and stores the normalized block; malformed hand-edits are
surfaced by verify-closeout, never silently ignored.

**Phase (b) — auto-closeout.**
- `scripts/board/verify-closeout.py` (new, idc03 15min job): for every
  doing/review dispatch card with `action.verified=true` + structured
  verify, waits until the exec checkout contains `origin/<default>`
  (post-chaba-repo-sync; 2h grace then one 'sync-stuck' comms), runs
  the checks read-only via `goals.run_goals`, POSTs `/verify-close`.
- board-api `POST /verify-close` → `do_verify_close`: re-checks
  `vc.close_gate()` UNDER the card flock — column doing/review,
  action.type=dispatch, verified=true, lane ∈ `verify_closeout.
  auto_close_lanes` (ssot.kanban.yml, default `[free_lane]`),
  recoverability ∉ `[R3,R4]`, review_kind verify, no open
  requests/ask — then closes all-green (column→done, `auto_close`
  record, `[verify]`-tagged evidence comms) or holds in review naming
  failing checks (fail-signature debounced). Results must cover every
  declared check id — partial green can't close.
- `merge-sweep.close_hold_reason` now holds ANY structured-verify card
  in review ("verify: pending — verify-closeout owns the close") — the
  old auto-close path can't bypass the contract. `kanban-act` skips
  structured-verify cards so `auto_done_when` can't race it.

**Phase (c) — deploy-window.**
`scripts/board/deploy-window.py` (new, idc03 30min job): collects
verified dispatch cards whose `verify.deploy_hosts` declare hosts,
groups by host, and per host converges ONCE — `git-safe-pull` when the
exec checkout is behind `origin/<default>`, then ONE
`render-jobs --host <id> --install` (local on idc03, ssh BatchMode
elsewhere). Debounced per (host, card-set) in
`~/.local/state/deploy-window.json`. Scope decision: ansible-managed
drift stays with ansible-converge-check's whitelisted apply loop —
deploy-window never runs raw ansible apply.

**Safety boundary** (same class rules as OPS-1726/emergency-brake):
auto-close only for lanes in `auto_close_lanes` (free_lane default)
AND recoverability not R3/R4 AND review_kind verify AND no open
requests. Prod/destructive/spend cards keep the human gate.

## Files

- `scripts/lib/goals.py` — ssot-check kind + selftest
- `scripts/board/verify_contract.py` — NEW contract module
- `scripts/board/verify-closeout.py` — NEW runner
- `scripts/board/deploy-window.py` — NEW runner
- `scripts/board/board-api.py` — verify validation + /verify-close
- `scripts/board/merge-sweep.py` — verify-pending hold
- `scripts/ada/kanban-act.py` — skip structured-verify cards
- `docs/ssot/kanban/ssot.kanban.yml` — card_schema doc + verify_closeout policy
- `docs/ssot/infrastructure/ssot.jobs.yml` — 2 new job entries
- `systemd/generated/idc03/{verify-closeout,deploy-window}.{service,timer}` — rendered
- `tests/board/test_verify_contract.py` — 17 unittest cases
- `docs/ssot/jobs/board/2026-12-06-goal-driven-auto-closeout.yml` — design/runbook trail

## How to verify

- `python3 -m unittest tests.board.test_verify_contract` → 17 passed
- `python3 scripts/lib/goals.py --selftest` / `verify_contract.py --selftest` → ok
- `python3 scripts/render-jobs.py --host idc03 --ids verify-closeout,deploy-window` → units render
- Post-merge activation (idc03, exec checkout):
  `scripts/render-jobs.py --host idc03 --ids verify-closeout,deploy-window --install`
  (--install is LOCAL-ONLY; needs the merged manifest in
  `~/CascadeProjects/chaba` via chaba-repo-sync first)
- First live exercise: file a free_lane dispatch card with a
  structured verify: block; expect merge-sweep "verify: pending" hold
  → verify-closeout `[verify]` close comms.

## Known limits / follow-ups

- `verify:` prose-vs-structured discrimination is by YAML type
  (scalar vs map/list) — documented in ssot.kanban.yml; a card can't
  carry both meanings at once.
- deploy-window covers the chaba repo exec checkout only (v1); other
  repos' deploy_hosts entries defer with a comms note.
- verify `command` checks run arbitrary shell — read-only/--check-first
  is a documented authoring contract, not sandboxed (same trust level
  as expected_goals).
- auto_close_lanes starts at `[free_lane]`; widening is a deliberate
  SSOT edit after the close path proves itself.

lessons:
- verify: was ALREADY a card field — prose scalar owned by
  lifecycle-check.py verify_gate + board-invariants V1. Check field
  collisions against lifecycle/board-invariants before designing a
  new contract; shape-discrimination (scalar vs map) preserved both.
- Unquoted YAML scalars containing 'word: ' (e.g. name: 'verify:
  contract...') fail SSOT validation — job names/titles mentioning
  'verify:' must be quoted; the pre-commit SSOT gate caught it.
- render-jobs.py has no --dry-run; --out <dir> or plain render writes
  systemd/generated/<host>/ which IS tracked — new job entries need
  their rendered units committed too.
- goals.py check grammar was the right reuse target — extending it
  (ssot-check) beat a parallel verify-only grammar; card-pipeline and
  report-watch get the new kind free.
