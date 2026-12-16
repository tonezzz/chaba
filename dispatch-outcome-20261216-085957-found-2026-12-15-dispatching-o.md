# Dispatch outcome — lane-routing-consistency-fixes-stale-lan-9fc314 (OPS-2612)

## What changed

Commit `ae48b537ebf` on branch `dispatch/20261216-085957-found-2026-12-15-dispatching-o`.

### Fix 1 — stale `lane_envelope` on routing edits
- `scripts/board/board-api.py`: new `_drop_stale_lane_envelope(a)` pops
  `action.lane_envelope` plus the fields staging wrote alongside it
  (`agent_profile`/`task_class`/`target_host`/`artifact`) — but only
  while they still equal the envelope's values, so author-set pins
  survive. Called from `do_card_set` whenever `lane` or `executor` is
  edited, and from the `do_create` re-spawn path on lane/executor
  edits unless the caller supplies a fresh envelope.

### Fix 2 — claim-time consistency
- `scripts/board/dispatch_repos.py`: new `lane_envelope_conflict(card)`
  compares `lane_envelope.executor` (default `opencode`) against the
  RESOLVED executor (declared `action.executor`, else lane tables:
  LANE_MODELS→opencode, `devin`→devin, LANE_EXECUTORS map). Returns
  `"routing conflict, needs requeue: ..."` on mismatch.
- `board-api.py do_claim`: raises `RoutingConflictError` (subclasses
  `AttemptCapError` → 400 + persisted comms note) before claiming.
- `runner-agent.py`: `_lane_envelope_conflict`/`_free_lane_blocked`
  helpers defer to dispatch_repos with a local single-file fallback;
  `_claimable` holds conflicting dispatch cards and
  `executor_defer_reason` surfaces the reason ("(no attempt burned)").
- `kanban-dispatch.py`: `_verdict_reason` reports the conflict BEFORE
  the opencode-bound envelope skip (so the real reason shows), and the
  claim loop skips + `_defer_note`s on conflict.

### Fix 3 — data-locality routing
- `dispatch_repos.py`: `spec_hosts()` (ssot.jobs.yml `config.repo`
  keys, mtime-cached, fleet fallback), `spec_host_pin(card)`
  (`Runs on: <host>` / `host: <host>` spec convention, validated
  against fleet hosts, field-name mentions excluded),
  `spec_data_local(card)` (experiments/, set_pit_*, gold-thb,
  backtest(s), PIT panel/eval/data surfaces, run/compute/score verbs
  near repo paths), `free_lane_blocked(card)` → `"host-pin:<h>"` /
  `"data-local"`.
- `classify_lane`: `fl_block` skips free_lane in the kw loop AND
  vetoes a jevos-picked free_lane → devin. Explicit `action.lane`
  pins and timer-alerts keep precedence (author/ops intent wins).
- `board-api.py _apply_classify_at_queue`: stamps
  `action.target_host` from `spec_host_pin` when no host pin exists
  (host/target_host/runner all win).
- `runner-agent.py` vendored `classify_lane` + `scripts/jev/
  lane-classify-probe.py` mirror the veto in lockstep.

## Result / acceptance

- OPS-2601-class card (eval + "Runs on: tony-dell" + PIT panel data)
  now classifies `devin` on FIRST queue — no manual /card-set — and
  gets `target_host=tony-dell` stamped at queue time.
- Re-route after /card-set leaves no contradictory envelope: the
  envelope and its derived fields are dropped in the same edit.
- A leftover stale envelope (pre-fix cards, hand edits) can no longer
  be claimed: every claim path refuses with a persisted
  "routing conflict, needs requeue" note, no attempt burned.

## Tests

- New `tests/board/test_lane_routing_consistency.py` — 21 tests,
  all passing: envelope drop (incl. author-pin survival + non-routing
  edits), `lane_envelope_conflict` matrix, `do_claim` refusal +
  consistent claim, runner-agent claimable/defer, host-pin +
  data-local classify vetoes (kw + jevos paths, runner-agent parity),
  queue-time `target_host` stamping.
- `tests/board/test_queue_starvation.py::test_staged_lane_envelope_
  never_a_devin_claim` updated: executor=devin + stale envelope is
  now held as routing conflict (was: claimed); a clean devin card
  still claims.
- Regression: `test_queue_time_classify.py` +
  `test_lane_envelope_staging.py` + `tests/jev/
  test_lane_classify_probe.py` — 125 passed; queue_starvation claim
  subset — 8 passed.
- REPO_TESTS deliberately NOT extended: the 2026-12-14 prune moved
  lane-envelope/claim coverage to the scheduled full-suite runner
  (chaba-pytest-suite); the new file is picked up by `pytest tests/`
  discovery there.

## Verify

```
python3 -m pytest tests/board/test_lane_routing_consistency.py -x -q
python3 -m pytest tests/board/test_queue_time_classify.py \
  tests/board/test_lane_envelope_staging.py \
  tests/jev/test_lane_classify_probe.py -x -q
```

Manual: `POST /card-set {"set":{"executor":"devin"},"reason":"..."}`
on a staged card → `lane_envelope` gone from action; claim a card
with mismatched envelope → 400 "routing conflict, needs requeue" +
comms note.

lessons:
- claim-time gates that return "" vs raise matter: board-api do_claim persists comms only for AttemptCapError subclasses — RoutingConflictError subclasses it so the note survives the 400.
- The merge test gate's REPO_TESTS is a pruned fixed list; lane-envelope/claim coverage lives in the scheduled full suite — don't add files there expecting merge-gate evidence.
- spec_host_pin must validate candidates against ssot.jobs.yml config.repo keys — bare 'host:' regex alone false-positives on prose ("the host: a generic machine").
- runner-agent is single-file deployed: every dr.* dependency needs a local fallback (dr_module() + getattr) or the vendored copy silently loses the veto.
