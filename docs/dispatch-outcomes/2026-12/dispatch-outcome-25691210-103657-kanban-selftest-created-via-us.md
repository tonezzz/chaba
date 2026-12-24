# dispatch-outcome — kanban-selftest-71c594 (attempt 11, run 2026-12-10)

## Self-test loop verdict: PASS

Live evidence verified this run (no `spec:` block on the card — verified
by evidence per the known pitfall):

- queue: card re-queued 10:36, classified devin (fallback), idc02+idc03
  load-deferred, tony-dell claimed 10:36
- dispatch: `devin-task-25691210-103657-kanban-selftest-created-via-us`
  started 10:37 on tony-dell (this unit, active/running throughout)
- heartbeat: runner-agent oneshot fired clean at 10:37:35
- comms: progress + this outcome posted via board-api /comment —
  round-trip confirmed (comments visible on the card)

## Bugs found & fixed (dispatch branch)

Three real defects surfaced while verifying; all fixed in this worktree:

1. **Test-gate `pytest unavailable` held merges on uv-only runners**
   (`scripts/board/dispatch_repos.py`). 59 held merges since 12-01 —
   38 on mn01, 15 on tony-macbook — every one rescued minutes later by
   merge-sweep. mn01 has no pytest anywhere (system python3.14, no
   checkout venv) but does have `uv`. The gate now rewrites a
   python-led command to `uv run --quiet --no-project --with=<deps>
   python -m pytest …` when no venv/pin interpreter qualifies AND
   ambient python3 can't import pytest (`_needs_uv_gate` /
   `_uv_gate_cmd` / `_uv_pytest_prefix`). Deps come from
   `REPO_TESTS[repo]["uv_with"]` (chaba: pytest+pyyaml — the smoke
   set's only third-party imports; default pytest+pyyaml). Wired into
   `run_test_gate`, `_gate_failures`, and `_baseline_failures` so
   enumeration + baseline-compare work under uv too. Fail-closed
   unrunnable path is unchanged when uv is absent. Result reports
   `python: "uv"`.

2. **Pre-existing red test `test_lessons_banked_at_close_out`** (was
   red on master — masked by baseline-compare). Root cause: after the
   session branch lands, the three-dot diff `origin/master...HEAD` is
   empty (branch tip IS the merge-base), so a re-run close_out
   re-banked zero lessons. `_session_outcome_texts` now falls back to
   `_merge_delta_names`: finds the merge commit that carried the
   session head (ancestor of a non-first parent, NOT of the first —
   guards empty-session heads) and diffs `M^1..M` for outcome docs.

3. **Env-dependent red test `test_staged_card_claims_on_capable_host`**
   (`tests/board/test_lane_envelope_staging.py`). `_staged_lane_defer`
   probes the LIVE `lane_gate.admit`; host stage state (S0 vs the
   envelope's S3) decided pass/fail by where the suite ran. The test's
   contract is "a capable host claims" — `lane_gate.admit` is now
   stubbed to admit for the capable-host half.

Also bumped the `dispatch_repos` sha256 pin in
`scripts/devin/runner-tooling.manifest.json` (pin-contract gate).

## Verification

- `pytest tests/board/test_dispatch_close_out.py` — 63/63 pass
  (incl. 3 new uv-fallback tests + the previously-red lessons test)
- `pytest tests/board/test_lane_envelope_staging.py` — 52/52 pass
- Full chaba smoke-gate set (the REPO_TESTS["chaba"] command) —
  **514 passed, 15 subtests, 0 failures** in 86s
- `test_runner_tooling_contract.py` — 15/15 pass after pin bump

## How to verify after merge

- Next mn01 dispatch merge should show `test gate passed` (or
  `python: uv` in gate notes) instead of `pytest unavailable — merge
  held`; merge-sweep rescue comms for chaba-repo cards should stop.
- Re-run any dispatch close_out twice: second run still banks the
  outcome doc's lessons (upsert dedupes by key).

lessons:
- Runner hosts without pytest but with `uv` (mn01) held every merge on the fail-closed test gate — `uv run --no-project --with` is a viable ephemeral interpreter; check `shutil.which("uv")` before provisioning per-host venvs.
- Editing `scripts/board/dispatch_repos.py` REQUIRES bumping its sha256 in `scripts/devin/runner-tooling.manifest.json` in the same commit — `test_runner_tooling_contract.py` gates on it.
- `test_lane_envelope_staging` probes live `lane_gate.admit` — stage state on the host decides pass/fail; stub `admit` when the test contract is "capable host".
- Once a dispatch branch lands, `origin/master...HEAD` three-dot diffs go empty (tip == merge-base) — recovering "what the session added" needs the carrying merge commit's `M^1..M` delta, guarded by ancestor-of-non-first-parent AND not-ancestor-of-first.
