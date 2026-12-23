# dispatch outcome — kanban-selftest-71c594 (run 7, idc02)

## Verdict: self-test PASS + one real fix

The card has no `spec:` block (queue-request self-test); verified by live
evidence, same as runs 1–6.

### Loop evidence (all live, this session)

- Re-arm: Tony `/action do=retry` 2026-12-04 20:25 (attempts reset 2→0;
  the card had been auto-closed 12-02 21:58 and refusing hourly re-queues
  at the 2/2 cap since 12-03).
- Classify/defer: `idc03 defers: host overloaded (load/core 2.61 > 0.7)`
  and `mn01 defers: runner at local cap (1/1)` — the mn01 local-cap defer
  is a new wrinkle vs prior runs (idc03 load + push-guard only before).
- Claim → dispatch: idc02 claimed 20:26, unit
  `devin-task-20261204-202724-kanban-selftest-created-via-us` started 20:27.
- Heartbeat: board-api `/queue` shows idc02 heartbeat age ~54s with this
  unit in `active[]`; card shows `action.status=running, runner=idc02`.
- Comms round-trip: progress comment posted via `/comment` returned
  `{"ok": true}` and is visible on the live card.

### Fix landed on this dispatch branch

`answer-sweep.py apply_verb` had drifted from its docstring contract
("do_action equivalents"):

- `queue` had **no attempt-cap guard** — an answered "queue" request on a
  capped card set `status=queued` and re-armed straight into the claim
  churn the cap exists to stop (2026-11-24 fleet-wide retry storm). Now
  refuses `DEFER:attempt cap reached (att/max) — /action do=retry
  re-arms it`, parks `status=failed`, keeps the request flagged for a
  human.
- `retry` did `attempts + 1` while `do_action retry` resets `attempts=0`
  (fresh budget — the documented cap escape). The bump re-armed capped
  cards into the same cap, so an answered retry accomplished nothing but
  churn. Now resets to 0 and also pops `task_id` + `claim.session` and
  moves `done/review/doing → backlog`, matching `do_action retry`.
- `queue` also gained the `claim.session` pop and the `doing → backlog`
  column move for parity.

`_attempt_cap()` helper uses `dr.dispatch_attempt_cap` with an
env/`action.max_attempts` floor when the optional `dispatch_repos`
import is unavailable (same degrade-to-guard style as the close verb).

`REPO_TESTS["chaba"]` merge gate now includes
`tests/board/test_answer_sweep.py` (39 tests, ~0.4s) — the gate set
previously did not exercise the module at all.

`runner-tooling.manifest.json` `dispatch_repos` pin bumped in the same
change (required by `test_runner_tooling_contract`).

### Verification

- `pytest tests/board/test_answer_sweep.py` — 39 passed (3 new:
  cap-defer, under-cap queue, retry reset/claim cleanup).
- Merge-gate command (17 files incl. new answer-sweep entry) — see
  final gate run result; first run caught the manifest pin, fixed.
- Full `tests/board/` run: only failure is
  `test_control_pane_projection.py::test_pane_implemented_on_board_page`
  — pre-existing/environmental: it reads gitignored generated
  `stacks/web/public/apps/board2/index.html`, absent in a fresh
  worktree. Unrelated to this change.

### Observation filed (not fixed here)

Hourly comm pairs on the capped card — `tony: queue refused — attempt
cap reached (2/2)` then `ada: queued for processing` — with no actual
`status=queued` and no claim/park follow-through. `queued for
processing` is `do_action queue`'s success comm; the likely shape is
ada-voice's kanban tool POSTing `/action` without `from` (actor()
defaults to `tony` → the refusal) plus an optimistic `/comment
from=ada`. Carded as **ADA-1756** (backlog, low) — needs the ada-voice
repo (not vendored under `integrations/ada-voice`).

Remaining known drift (deliberately out of scope): sweep-queued cards
skip `_apply_classify_at_queue` (lane classify / kk_mac / claude
auto-route / lane_envelope staging) and the queue starve/unclaimable
warnings — claim-side defaults cover dispatch, but queue-time routing
hints are lost on the sweep path.

## Files changed

- `scripts/board/answer-sweep.py` — apply_verb queue cap guard + retry
  parity; `_attempt_cap` helper; docstring updated.
- `scripts/board/dispatch_repos.py` — gate command += test_answer_sweep.py.
- `tests/board/test_answer_sweep.py` — 3 new tests.
- `scripts/devin/runner-tooling.manifest.json` — dispatch_repos pin bump.
- `docs/ssot/kanban/cards/ada-kanban-queue-phantom-comms.yml` — via
  board-api `/card` (ADA-1756), not in this diff.

## How to verify

1. `python3 -m pytest tests/board/test_answer_sweep.py -x -q` → 39 pass.
2. Live card: `curl -s https://idc03.taila0626a.ts.net:10000/card/kanban-selftest-71c594`
   → `action.status=running`, `runner=idc02`, comms show this session.
3. `curl -s https://idc03.taila0626a.ts.net:10000/queue` → idc02 host
   heartbeat fresh with this unit under `active`.

lessons:
- answer-sweep apply_verb is a SECOND queue/retry door — every do_action guard (attempt cap, claim cleanup, column honesty) must be mirrored there or answered requests bypass it.
- dispatch_repos.py is sha256-pinned in scripts/devin/runner-tooling.manifest.json — any edit needs a pin bump in the same commit or test_runner_tooling_contract fails the merge gate.
- The chaba merge-gate pytest set (REPO_TESTS) did not include test_answer_sweep.py — a module can drift for weeks ungated; check gate coverage when fixing board mutation paths.
- mn01 runner now defers on 'runner at local cap (1/1)' — a third defer reason alongside idc03 load and push-guard; /queue verdicts are the authoritative defer evidence.
- 'queued for processing' comms can be phantom: only do_action's success path writes it, so an ada-sourced one on a refused card means a second write path or an optimistic comment — verify status, not comms text.
