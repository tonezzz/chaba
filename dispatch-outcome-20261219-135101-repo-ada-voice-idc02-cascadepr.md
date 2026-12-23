# Dispatch outcome — ada-ocb-eval-flake-ssot-cases-fail-while-b7b456 (attempt 3)

## Result: no-op — work already delivered and verified

This card was completed by dispatch `20261219-131111-repo-ada-voice-idc02-cascadepr`
before this run started: merge-sweep auto-closed it at 2026-12-19 13:23
(`auto_close.verified: true`, outcome doc
`dispatch-outcome-20261219-131111-repo-ada-voice-idc02-cascadepr.md` in this
worktree's history). This attempt re-verified the deliverable end-to-end
rather than re-implementing it.

## Verified state (this run, 2026-12-19 ~13:55 +07)

- ada-voice origin branch `dispatch/20261219-131111-repo-ada-voice-idc02-cascadepr`
  exists at commit `5055f33` ("ocb-eval: tolerate transient mddb-cms wedges
  (retry + degraded)") — option (c), both layers:
  - `opencode/ada_mcp.py`: `_mddb_post`/`_memory_mddb_post` route through
    `_post_with_retry` — 3 attempts, 2s/5s backoff, transport errors only
    (`URLError`/`TimeoutError`/`ConnectionError`/`http.client.HTTPException`);
    `HTTPError` raises immediately. All call sites are reads.
  - `scripts/ocb-eval.py`: `_infra_error()` marks cases DEGRADED (excluded
    from score, exit stays 0) on `ok:false` infra errors AND graceful
    per-source `error`/`errors` entries incl. `<src>:deadline` markers.
  - +8 tests across `tests/test_ocb_eval.py` and
    `tests/test_opencode_ada_mcp_mddb_retry.py`.
- chaba gitlink `ada-voice-wt` on master = `5055f33` (bump merged in
  `a4bf0bae`).
- Independent re-verification from a fresh fetch of `5055f33`
  (`/tmp/av-check`):
  - `pytest tests/test_ocb_eval.py tests/test_opencode_ada_mcp_mddb_retry.py`
    → **14 passed**.
  - `python3 scripts/ocb-eval.py --dry-run` (healthy) → **10/10 PASS**, exit 0.
  - `ADA_MDDB_CMS_URL=http://127.0.0.1:9/v1 ADA_MDDB_MEMORY_URL=...` (simulated
    wedge) → **7 PASS + 3 DEGRADED, 0 FAIL**, exit 0 — exactly the done-when.
- Pending delivery step (not this card's gap): `5055f33` is NOT yet an ancestor
  of ada-voice `main` (`435ef40`). merge-sweep's `sweep_stranded_branches`
  origin-reconcile scans `origin/dispatch/*` on ada-voice
  (`MERGE_SWEEP_TARGETS` maps ada-voice → `~/CascadeProjects/ada-voice`,
  branch `main`) and will merge it on its next pass; the
  `ada-ocb-bridge-sync` timer then fast-forwards `~/CascadeProjects/ada-bridge`
  so idc02's ocb-eval picks it up. If the wedge flake recurs before that
  merge lands, the timer-alert will fire again — that's the reconcile lag,
  not a defect in the fix.

## Card comms

Posted status + no-op note to the card via board-api
(`https://idc03.taila0626a.ts.net:10000` — note `127.0.0.1:8787` is
idc03-local and refused from tony-macbook).

lessons:
- Dispatch retries can arrive after merge-sweep already auto-closed the
  card — check `auto_close`/`action.status` in the card YAML and
  `git log --grep=<card>` for a prior `dispatch/<tid>` before writing code.
- board-api `127.0.0.1:8787` only answers on idc03; from other hosts use
  `https://idc03.taila0626a.ts.net:10000` (same paths, no /apps prefix).
- Verifying a foreign-repo dispatch deliverable without touching the live
  checkout: `git init` + fetch the `origin/dispatch/*` ref into /tmp and run
  the repo's own tests there (`uv run --with pytest --with pyyaml`).
