# Dispatch outcome — jobrun-regress-ansible-converge-check-tony-dell

## What changed

- `scripts/ops/converge-check.py` now runs the independent `ansible-playbook --check --diff` CONVERGES pairs through a bounded `ThreadPoolExecutor` (`CONVERGE_CHECK_WORKERS`, default 4; `1` restores sequential behavior). Results are indexed back into CONVERGES declaration order, so digest grouping, auto-apply ordering, fixture output, and board cards stay deterministic. Each completed check prints a progress line with elapsed seconds.
- `tests/ops/test_converge_check.py` adds coverage for parallel ordering/worker bound, sequential fallback, and env parsing.
- `tests/ops/test_embed_pool_render.py` was updated for the already-stale embed-pool SSOT membership (idc02 overflow, kk-mac `:11447`, tony-dell `:11446`); this was a pre-existing master fast-gate failure encountered while verifying the branch.
- `docs/ssot/jobs/infrastructure/2026-12-12-converge-check-parallel-check-phase.yml` records the timeout evidence, fix, verification, rollback, and done condition.

## Result

Root cause: `ansible-converge-check` had grown to 95 sequential check pairs under a 60m `TimeoutStartSec`; the last green run with 88 pairs already took about 47 minutes, and later runs timed out with no progress output. The fix reduces the check phase to roughly a quarter of the prior wall time at the default worker count while preserving output order and adding per-check progress for future timeout diagnosis. Commits on `dispatch/20261212-195915-job-run-regression-ansible-con`: `b6b8b41493f` (fix + tests) and `8a1e71c44c5` (job SSOT trail).

## Verification

- `python3 -m pytest tests/ops/test_converge_check.py tests/ops/test_embed_pool_render.py -q` — 59 passed.
- `python3 -m unittest tests.ops.test_converge_check -q` — 51 tests OK.
- `python3 -m py_compile scripts/ops/converge-check.py tests/ops/test_converge_check.py tests/ops/test_embed_pool_render.py` — clean.
- `git diff --check origin/master...HEAD` — clean.
- `git merge-tree --write-tree HEAD origin/master` — clean merge, no conflicts.
- Import smoke: `len(CONVERGES)=95`, `CHECK_WORKERS=4`.

## Notes

- No `ssot.jobs.yml`/unit change was needed; the job execs the repo script and repo-sync will pick it up after merge. `CONVERGE_CHECK_WORKERS` can tune concurrency without another code change.
- Live proof is the next scheduled `ansible-converge-check.service` run on tony_dell completing inside 60m; job-run-distill should clear the rc-streak after a green envelope.

lessons:
- Long silent phases need progress logs before they need more timeout; the check phase now names the completed/in-flight boundary.
- `subprocess.run` parallelizes safely with threads because it releases the GIL; preserve deterministic output by collecting indexed futures.
- A pre-existing unrelated fast-gate failure can block branch verification; label it separately rather than hiding it.
