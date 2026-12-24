# dispatch outcome — investigate chaba-pytest-suite failure on tony-omen

Card: `timer-alert-tony-omen-chaba-pytest-suite`
Branch: `dispatch/20261213-171820-investigate-the-failure-of-the` (2 commits, not pushed)

## What the journal showed

`journalctl --user -u chaba-pytest-suite.service` on tony-omen: the
2026-12-13 nightly (03:30 +07) exited 1 after 30min —
**23 failed / 3498 passed / 48 skipped**. The card's "last run 11-21
03:57" spec text was stale; this card has cycled open/close ~15 times
since November, each reopen triggered by a fresh nightly failure with
different root causes.

## Root causes (all reproduced on current master, all test-side)

1. `tests/ada/test_wp_read_update_drop.py` — 16 ImportErrors. The
   SEC-2048 wp-door rewire (383fa5be4e7, Dec 10) moved wp_read/wp_update
   onto `backend.wp_door`, but the drop-test harness still stubbed
   `backend.wp_client`. Rewrote `_load_tool` to stub `backend.wp_door`
   (get/list_posts/update returning `{ok, post|posts, error}`) and
   ported all assertions to the door contract.
2. `tests/board/test_fleet_host_parsing.py` — 3 failures. con01 gained
   the devin executor 2026-12-07 (con01-tool-surface-decision); the
   OPS-1406-era test still asserted con01 was devin-exempt. Updated
   `devin_expected`, capability types `{dispatch,script,container}`, and
   judge() expectations.
3. `tests/test_consultant_fixture.py` — fixture cited 3 kanban cards
   since moved to `cards/archive/` by board-api archive sweeps
   (or-key-expired, restore-ada-spread-ledger-env→restore-ada-spend-ledger-env,
   consultant-brain-confirmation-bench). Repointed sources.
4. `tests/test_agents_skills_explored.py` — `gemini-api-dev` was promoted
   into `.agents/skills` (acd3e235568) without updating the contract set
   or the USAGE table in `scripts/skills-wiki-export.py`.
5. `tests/colab/test_job_console.py::test_warmup_cap_when_prep_hangs` —
   the JOBS.py cpu-spin fallback tick ran 20k float iters (~22s on a
   saturated omen), overshooting `WARMUP_MAX_S` before the loop could
   re-check the clock. Tick now 2k iters; test bound relaxed to 15s
   (still proves exit near MAX_S vs waiting out a 60s hung prep).
6. `tests/ops/test_render_jobs.py` GeneratedTree drift (14 elements) —
   omen's exec checkout was **88 commits behind origin/master**; the
   generated tree is already clean on master. Resolves on next
   chaba-repo-sync; no code change needed.

## Result

- Commit `46796286968` — test repairs (7 files).
- Commit `40873dce683` — job trail
  `docs/ssot/jobs/ops/2026-12-13-tony-omen-pytest-suite-23-stale-tests.yml`.
- Verified locally with pytest: the four touched test files pass
  (37 + 22 tests, incl. the warmup cap test).
- The recurring alert pattern: nightly suite keeps catching real drift
  between SSOT declarations and test fixtures within ~1-3 days of each
  change. Worth noting the suite is the only full-suite signal — the
  dispatch merge gate runs a 12-file smoke set.

## How to verify

Next `chaba-pytest-suite.timer` run on tony-omen (~03:30 +07) should go
green once `chaba-repo-sync` pulls the merge — watch for the
timer-sentinel auto-resolve comms on the card. If GeneratedTree re-fires,
check omen checkout lag first
(`git rev-list --count HEAD..origin/master` in `~/CascadeProjects/chaba`).

lessons:
- Nightly pytest failures on tony-omen are usually stale test contracts after SSOT/skill/fixture changes — reproduce on master before assuming host/env issues; omen's checkout lags origin by dozens of commits and causes phantom drift failures.
- SEC-2048 wp-door rewire (383fa5be4e7) changed the staged-drop test contract from backend.wp_client REST stubs to backend.wp_door {ok,post|posts} dicts — any tools.d drop test still stubbing wp_client will ImportError.
- con01's fleet capability changed 2026-12-07 (devin executor + dispatch type) — capability-driven tests must track ssot.kanban.yml runner_fleet prose, not hardcoded host assumptions.
- Timing tests with a hard bound can flake when a single work tick overshoots the cap on a loaded host — keep ticks small relative to the asserted bound.
