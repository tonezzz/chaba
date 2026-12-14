# dispatch-outcome — merge-test-gate-timeout

Card: `merge-test-gate-timeout` — chaba merge test gate (`REPO_TESTS['chaba']`,
timeout=240) flaked on "suite timeout" holds, worst on idc03 (4 cores, load 6-8).

## What changed (commit 39533fb9c1f, branch dispatch/20261214-152855-dispatch-repos-py-repo-tests-c)

Option **(b)+(c)** per the card recommendation, plus two gate-robustness fixes
found along the way:

1. **Pruned smoke set** — `REPO_TESTS['chaba']` in `scripts/board/dispatch_repos.py`:
   21 files / 539 tests / ~175s (idc02) → **8 files / 211 tests**. Kept the merge
   path: `test_dispatch_close_out`, `test_merge_sweep`,
   `test_dispatch_repos_registry`, `test_claim_order`, `test_runner_push_guard`,
   `test_worktree_gc`, `test_board_api_mutations`, `test_ssot_validate_refs`.
   Pruned coverage (queue/claim lifecycle, lane envelope, answer-sweep, wiki,
   conformance, spec-enrich) remains in the scheduled nightly
   `chaba-pytest-suite` job (ssot.jobs.yml, tony-omen). Comment in code documents
   the split.

2. **Load-aware timeout** — new `gate_timeout_s(cfg_timeout)`: scales the suite
   budget by `loadavg(1m)/ncpu`, clamped to `[timeout, min(timeout*3, 600s)]`.
   Sub-minute fixture budgets pass through. Wired into `run_test_gate`,
   `_gate_failures`, `_baseline_failures`. Env knobs: `KANBAN_TESTGATE_LOAD_MAX`,
   `KANBAN_TESTGATE_TIMEOUT_MAX`. Unit test pins the behavior
   (`test_gate_timeout_scales_with_load`).

3. **Served-checkout venv fallback** — `SERVED_VENV_CHECKOUTS = {"chaba":
   "~/CascadeProjects/chaba-tony-dell"}` added to `_venv_python_candidates`.
   idc03's exec checkout has no `.venv`, system `python3` lacks pytest, and uv is
   absent — every chaba gate there resolved unrunnable and held merges
   fail-closed (OPS-1191) even though the served tree's `.venv` has pytest 9.2.0.

4. **Hermetic fix (found during verification)** — `test_board_api_mutations.py`
   `DoorTestBase.setUp` now pins `_lesson_write_env → ("off", {})` and stubs
   `_mddb_post`. `do_lesson` was reaching the LIVE wiki + MDDB `chaba-lessons`
   on any host whose `wiki-h3-gizmo.env` sets `WIKI_EDUCATION_WRITE=wiki`
   (idc03) — and the MDDB mirror write leaked on every host regardless of mode.

## Live pollution found + cleaned

The unfaked seams had been polluting production since **2026-11-19** — every run
of this test file anywhere wrote fixture lessons ("Object Storage"/"hi"/"แปล",
topic "t") into `chaba-lessons` MDDB and, on wiki-mode hosts, the Education:
namespace.

Verified all revisions of `Education:Object Storage` were fixture content — the
page was *created by the test* on 2026-11-19 (first revision carries the test's
deterministic event_id). No real lesson ever existed under that topic.

Cleanup performed on idc03 (2026-12-14):
- MDDB `chaba-lessons`: deleted `lesson-0eb6ad2333e2` (Object Storage) and
  `lesson-e358efa489f5` (topic "t") — both `status:"deleted"`.
- Wiki: deleted page `Education:Object Storage` (api logid 561, reason recorded).
  `Education:T` never existed (that test's wiki path never landed).

## Measured headroom (done-when)

- **idc03, load ~6** (the flake condition): `204 passed, 7 skipped, 15 subtests
  in 77.67s` — vs the old set that could not fit 240s under this load. ~3.1x
  headroom under the configured budget; `gate_timeout_s` would scale to 360s
  anyway at that load.
- **idc02, load ~3**: `211 passed, 15 subtests in 103.88s`.
- Per-file hotspots that drove the timeout: `test_dispatch_close_out` 60s,
  `test_queue_time_classify` 41s (one 40.8s outlier), `test_merge_sweep` 36s,
  `test_stalled_claim_lifecycle` 19s — the kept core is ~96s of that on idc02.

## How to verify

- `git show 39533fb9c1f` — REPO_TESTS prune, `gate_timeout_s`,
  `SERVED_VENV_CHECKOUTS`, runner-tooling pin bump.
- Re-run the gate set: `python3 -m pytest tests/board/test_dispatch_close_out.py
  tests/board/test_merge_sweep.py tests/board/test_dispatch_repos_registry.py
  tests/board/test_claim_order.py tests/board/test_runner_push_guard.py
  tests/board/test_worktree_gc.py tests/board/test_board_api_mutations.py
  tests/test_ssot_validate_refs.py -x -q`
- Pollusion check: `POST /lesson {"op":"list","source":"mddb"}` should no longer
  return the fixture slugs; wiki `Education:Object Storage` should be absent.

## Notes / follow-ups

- Other pruned test files may carry similar unfaked seams (they still run in the
  nightly suite — pollution risk persists there until audited). The mutations
  fix travels with the file, so the two known leaks are closed.
- `merge-sweep.py merge_strict` does NOT run pytest — the gate lives only in
  `close_out` on the runner host; "run gate on least-loaded host" is not a
  merge-sweep feature (verified in code).
- The 90-commit-behind warning on the worktree is normal for dispatch worktrees;
  close-out rebases.

lessons:
- `test_board_api_mutations.py` was never hermetic: `do_lesson` hits live wiki/MDDB unless `_lesson_write_env` and `_mddb_post` are stubbed — it polluted chaba-lessons + Education:Object Storage since 2026-11-19. Any board-api door test that doesn't fake a seam leaks to prod.
- Wiki page "first revision" can itself be pollution — check `rvprop=ids|timestamp|comment` history before assuming a page predates the incident; Education:Object Storage was created BY the test.
- MDDB `chaba-lessons` revisions cap at ~50 — chronic all-day pollution evicts the real history; the wiki page's own revision history is the better forensic source.
- dispatch_repos.py is runner-tooling pinned: any edit needs the sha256 bump in `scripts/devin/runner-tooling.manifest.json` in the SAME commit or pre-commit blocks.
- On idc03, pytest lives only in `~/CascadeProjects/chaba-tony-dell/.venv` — system python3 has none and uv is absent; gate interpreter resolution must include served-checkout venvs or chaba merges hold unrunnable.
