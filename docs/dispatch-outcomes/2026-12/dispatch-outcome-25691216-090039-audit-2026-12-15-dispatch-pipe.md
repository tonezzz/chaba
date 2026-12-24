# Dispatch outcome — dispatch-hygiene-jev-lane-lock-free-writ-8bc5bb (OPS-2615)

Audit 2026-12-15 dispatch-pipeline findings S7/S8/S9 against
`scripts/board/kanban-dispatch.py`. Dependency (claim-cycle race card,
OPS-2613) had already landed as 060c37215c7 — confirmed ancestor of
this branch.

## What changed

**S7 — JEV_LANE lock-free write (fixed).** `start_pending` loaded the
card before any lock and `save_card()`'d the lane/lane_source/model
classification directly — a read-modify-write stomp vs board-api
writes. The classification now persists via new
`_persist_lane_classification()` which runs inside `_with_lock` on a
fresh `load_card` re-read; a lane pinned during the unlocked window
wins (persist skipped). In-memory values still drive this pass's
model/env decisions, so launch behavior is unchanged.

**S9 — push probe under flock (fixed).** `push_capable()` could run a
~45s `git push --dry-run` inside the phase-A card flock on a
`_PUSH_PROBE_CACHE` miss (TTL 300s; repos outside the phase-A0 prescan
warm set). New `push_capable_locked()` is tri-state: declared
`push:<repo>` label or fresh cache → True/False; miss → None. The
claim loop defers the card with a debounced `_defer_note` on None
(fail-closed, self-heals next pass when prescan re-warms).
`_flag_unclaimable` and the in-lock `wc.evaluate` now receive
`_push_probe_cache_only` (miss = "unproven" → True, so absent evidence
never flags a card unclaimable). Unlocked `push_capable` is unchanged —
the prescan warm and `verdict_pass` still probe for real.

**S8 — ops_event collection (verified, no code change).** The audit
premise was stale: `ops_event` already POSTs to mddb-ops
`http://100.123.163.11:11025/v1` collection `ada-ha-events-tony` — the
split moved planes, not collection names. Verified live: collection
holds 18,495 ops-event docs current to 2026-12-16; a probe
`kanban_retry` doc round-tripped (`ops-kanban-retry-20261216020359179443`)
and `ops-digest.py` reads the same collection+plane, counting every
ops-event doc's `type`. The in-code comment was accurate, not stale.

## Adjacent finding (carded)

`ops-digest.py` fetches `kind=ops-event, limit=100` against ~18.5k docs
and `/v1/search` has no sort — the "last 100" is an arbitrary page, so
fresh events are missed (digest printed "all quiet" while same-day
docs existed). Filed as **OPS-2641**
(`ops-digest-limit-100-arbitrary-page`).

## Files

- `scripts/board/kanban-dispatch.py` — +`_persist_lane_classification`,
  +`push_capable_locked`, +`_push_probe_cache_only`, claim-loop defer,
  two probe call-site swaps.
- `tests/board/test_claim_cycle_races.py` — `LaneClassificationPersistTest`
  (3 tests) + `PushProbeLockedTest` (7 tests); file already in the
  chaba merge-gate `REPO_TESTS` list.
- `docs/ssot/jobs/board/2026-12-16-dispatch-hygiene-s7-s9.yml` — trail.

## Verification

- `pytest tests/board/test_claim_cycle_races.py` — 29 passed.
- Full chaba merge-gate set (REPO_TESTS command) — 245 passed,
  15 subtests, 83s.
- Live MDDB probe doc confirmed retrievable via
  `filterMeta type=kanban_retry` on :11025.

Commit `a14a447243d` on `dispatch/25691216-090039-audit-2026-12-15-dispatch-pipe`
(not pushed — merge-sweep owns landing).

lessons:
- Audit line-number findings go stale fast — S8's "dead collection"
  was already fixed by the plane move; always probe the live endpoint
  before changing writer code.
- `/v1/search` on mddb has no sort — `limit=N` returns an arbitrary
  page, so "latest N" queries silently sample. Check collection size
  before trusting recency windows.
- For lock-free→locked write-backs, the established pattern is a
  small `_with_lock(apply)` that re-reads and no-ops when a newer
  writer already stamped the field — reuse it rather than inventing
  merge logic.
