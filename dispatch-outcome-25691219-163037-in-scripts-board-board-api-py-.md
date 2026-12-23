# dispatch outcome — devin-lane-adaptive-cap

## What changed

`scripts/board/board-api.py` — adaptive effective cap layered under the
static `BOARD_API_DEVIN_CAP` for the fleet devin-lane semaphore:

- Lane state (`devin-lane.json`) gains `effective_cap` (init =
  `DEVIN_LANE_CAP`), `cap_decay_until`, `cap_recover_anchor`.
- `_devin_lane_brake_sync`: on a NEW hold window only (first arm or arm
  after lapse — extensions of an active hold do not re-decay), sets
  `effective_cap = max(1, min(live, prev_eff) - 1)` where `live` =
  current inflight leases, and stamps `cap_decay_until = now +
  BOARD_API_DEVIN_CAP_DECAY_S` (default 18000s/5h, env-tunable).
- `_devin_lane_gate` cap check uses `min(DEVIN_LANE_CAP,
  effective_cap)`; brake-hold and stagger logic untouched.
- `_devin_lane_cap_recover` (runs inside `_devin_lane_reconcile`, so
  every lane op + the status GET advances it): once `now >
  cap_decay_until` with no active brake, `effective_cap` += 1 per
  `BOARD_API_DEVIN_CLEAN_S` (default 3600) up to `DEVIN_LANE_CAP`;
  bookkeeping pops on full recovery.
- `/devin-lane` status (GET + `op=status`) and acquire/check responses
  expose `effective_cap` and `cap_decay_until`; `cap` still reports the
  static ceiling.

`tests/board/test_devin_lane_gate.py` — 2 new tests covering the card's
required sequence (brake at live=3 → 2; second brake → 1; floor 1;
recovery back to 3) plus partial-step recovery and extension-no-decay.

`docs/ssot/jobs/kanban/2026-12-19-devin-lane-adaptive-cap.yml` — job
trail per dispatch rules.

## Interpretation note

Spec said `effective_cap = max(1, live-1)`. Implemented as
`max(1, min(live, prev_eff) - 1)`: with live pinned at 3, pure `live-1`
would hold the cap at 2 forever and could never reach the spec's own
"second brake → 1" test expectation. The `min()` form still uses
inflight and additionally keeps stepping down on repeated brakes —
strictly more conservative, never raises the cap on a brake.

## Bug caught during testing

First cut stamped `brake["hold_since"]` before calling
`_devin_lane_reconcile` inside the new-window branch; reconcile then
saw `hold_since` set against the lapsed `until` and zeroed it as
already-banked (hold-time accounting corrupted, second brake treated
as extension→wrong decay). Fixed by reconciling first, then stamping.

## Verification

- `pytest tests/board/test_devin_lane_gate.py -x -q` — 24 passed.
- `RUNNER_DEVIN_LANE=0 pytest` over the 7 related board suites —
  305 passed, 17 subtests (5min).
- Pre-commit gates: SSOT YAML valid, optimize gate clean.

## Deploy note

board-api runs from the served checkout on idc03 — activates on merge +
normal pull/restart; no manual deploy in this dispatch.

lessons:
- In board-api's `_devin_lane_brake_sync`, call `_devin_lane_reconcile` BEFORE stamping `brake["hold_since"]` — reconcile treats hold_since+stale until as an already-banked lapsed window and zeroes it.
- Adaptive-cap decay formula `max(1, live-1)` alone can't satisfy "repeated brakes step down" when inflight stays high — `min(live, prev_eff)-1` is the working form.
- `_expire_lane_hold`-style test helpers must write state BEFORE mutating other fields, or the later `write_text` resurrects the stale brake.until and silently blocks recovery paths.
