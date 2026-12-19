# Dispatch outcome — ada-ocb-eval-flake-ssot-cases-fail-while-b7b456

## Task

Repo ada-voice (idc02 `~/CascadeProjects/ada-voice`): make the ocb-eval
resilient to transient MDDB CMS (:11027) wedges instead of failing the
whole run. Card options (a) retry `_ssot_get_doc`/`_mddb_post`, (b)
degraded-not-failed on connection/timeout `ok:false`, (c) both.
Done-when: simulated :11027 refusal => PASS or DEGRADED, never FAIL;
healthy run still 10/10.

## What changed (option c — both layers)

Delivered on ada-voice branch
`dispatch/20261219-131111-repo-ada-voice-idc02-cascadepr`, commit
`5055f33`, **pushed to origin** (merge-sweep reconciles
`origin/dispatch/*` refs; the chaba-side close_out only sees the
chaba session repo, so the topic-branch push is the delivery path —
same mechanism close_out uses for session branches). Worktree:
`./ada-voice-wt` inside this dispatch worktree (registered in
`~/CascadeProjects/ada-voice`'s worktree list).

- `opencode/ada_mcp.py` — `_mddb_post` and `_memory_mddb_post` now go
  through `_post_with_retry`: 3 attempts, 2s/5s backoff, retrying only
  transport-level failures (`URLError`, `TimeoutError`,
  `ConnectionError`, `http.client.HTTPException`). `HTTPError` and
  non-transient errors raise immediately. Verified every call site is
  a read (`get`/`search`/`fts`/`vector-search`), so retry cannot
  double-apply a mutation. `_MDDB_MAX_ATTEMPTS`/`_MDDB_RETRY_BACKOFF_S`
  are module constants for tests.
- `scripts/ocb-eval.py` — new `_infra_error()` detects infra failures
  in tool results in BOTH shapes the bridge emits: hard failures
  (`ok:false` + error) and graceful degradation (`ok:true` with
  per-source entries under `error`/`errors` keys, recursively — covers
  `memory.errors` nesting and `<src>:deadline` budget markers that
  `ada_context_pack`/`ada_memory_search` emit when the mddb retries
  eat their source deadline). Matching cases are marked DEGRADED
  (excluded from score; exit stays 0). Live mode also degrades on
  infra-patterned non-zero exits, matching the existing quota contract.
- `tests/test_ocb_eval.py` — +3 tests (infra ok:false degrades,
  non-infra ok:false still FAILs, detector incl. nested errors and a
  content false-positive guard).
- `tests/test_opencode_ada_mcp_mddb_retry.py` — new, 5 tests: retry
  succeeds after transient failures, gives up at max attempts, never
  retries HTTPError/non-transient, memory endpoint shares the path.
- `docs/ssot/jobs/ada/2026-12-19-ocb-eval-mddb-wedge-resilience.yml` —
  job doc with goal/scope/verification/rollback.

## Verification (live, from con01)

- Unit: `pytest tests/test_ocb_eval.py
  tests/test_opencode_ada_mcp_mddb_retry.py` => 14 passed; the wider
  `test_opencode_ada_mcp_*` suite => 90 passed.
- Healthy run: `python3 scripts/ocb-eval.py --dry-run` => **score
  10/10**, wall 15.4s, exit 0.
- Simulated wedge: `ADA_MDDB_CMS_URL=http://127.0.0.1:9/v1 python3
  scripts/ocb-eval.py --dry-run` => **7 PASS + 3 DEGRADED, 0 FAIL**,
  exit 0. DEGRADED: ssot-host-spec-tony-macbook (conn refused),
  ssot-deploy-flow-discovery (`ssot:deadline` — retries consumed the
  source budget), memory-search-lessons (conn refused + board-api
  read timeout). Board-api-only cases still PASS.

## Notes / caveats

- The first wedge run still showed 2 FAILs — both were `elapsed >
  budget`, not content fails: `ada_context_pack`/`ada_memory_search`
  degrade gracefully (ok:true) and report `"<src>:deadline"` rather
  than exception text, so the infra detector initially missed them.
  Fixed by scanning `error`/`errors` fields recursively and matching
  `:deadline` markers.
- Retry backoff (7s/call worst case) can push a degraded case past its
  `max_elapsed_s` — cosmetic under DEGRADED (fails are recorded but
  don't affect score/exit), and it only happens while the service is
  actually wedged.
- Board-api (`_get_json`/`_post_json`) was left without retry —
  different failure domain, out of card scope.
- Prior attempt (attempt 1) never ran the code — opencode profile
  admission refused (`supervised_required`); this run is the first
  real implementation.

lessons:
- Foreign-repo dispatch cards: the deliverable branch must reach
  `origin` — merge-sweep's stranded-branch reconcile only scans
  `origin/dispatch/*` refs, and close_out only pushes the session
  repo (meta.repo=chaba here). Push the topic branch via ssh
  (`git push git@github.com:... HEAD:refs/heads/dispatch/<tid>`) —
  https origin has no credential helper on con01.
- `ada-voice-wt` inside a chaba dispatch worktree is a TRACKED gitlink
  on master — `git worktree add` into it flips the gitlink; commit the
  bump deliberately (close_out's `git add -A` checkpoint would sweep
  it anyway).
- Graceful-degradation tools (`ada_context_pack`, `ada_memory_search`)
  report per-source failures as `"<src>:deadline"` / `"<src>:<exc>"`
  under `errors[]`, never `ok:false` — infra detectors must scan
  error fields recursively, not just the top-level `error`.
- Under a wedge, mddb retries (3x + 7s backoff) exceed the tools'
  internal source deadlines — expect `:deadline` markers, and case
  `max_elapsed_s` budgets will trip; that's DEGRADED, not FAIL.
