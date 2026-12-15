# Dispatch outcome — repo-sync-recover-wip-rescue-reverts-tra-d05a83 (attempt 4, tony-omen)

## What happened

This card is a duplicate of `lab-job-output-csvs-vs-repo-sync-recover`
(now **done**). The prior dispatch on this card implemented **option A**
(exclude `experiments/**/data/**` from the rescue commit) on
`dispatch/20261215-110427-found-via-lab-usd-thb-stale-si`
(`7f1a2daf321` + outcome `ef3e067af75`, pushed to origin). Merge-sweep
held it twice: (1) test gate fail-closed — "pytest unavailable — no test
evidence" on tony-macbook (OPS-1191 behavior, runner env not the diff);
(2) merge conflict after Tony landed **option B** directly as
`21454567f8b` ("preserve-and-reapply tracked job outputs on wip-behind
rescue", 2026-12-15 11:13). Tony answered the merge-conflict request:
"resolve — let devin resolve the conflict and land it".

## Resolution

Option A was **not** ported. Master already has option B, which is
strictly stronger: the rescue branch still carries the full WIP *and*
the live diff for `repo_sync_preserve_paths` is captured pre-rescue and
re-applied post-pull (apply → --3way → rescue-branch checkout fallback),
reported as `preserve_reapplied` in the per-host result JSON. Excluding
data paths from the rescue commit (A) would have been redundant on top.

This attempt lands the two gaps B still had, on current master
(`2f6fed09aaf`), commit `15ebe09d82b`:

1. **Coverage**: `repo_sync_preserve_paths` gains
   `':(glob)experiments/*/data/**'` — every experiment's tracked
   `data/` outputs are preserved, not just `gold-thb-usd-causality`
   (pm25-lab, kasset-fund-recon, fdi-sector-impact, future labs share
   the append-by-job pattern). Pathspec verified live against
   `git diff HEAD --` and `git checkout <ref> --` in this worktree.
2. **Guard** (the card's visibility ask, adapted to B semantics): when
   the preserve patch is non-empty and *all* re-apply paths fail, the
   result JSON now emits `"preserve_failed": true`, and the summarize
   play collects `preserve_failed_hosts` into the board-api notify
   comment — notifying even with zero attention hosts. Under B the
   rescue branch legitimately contains data paths every run, so the
   attempt-A "rescue contains experiments/**/data" flag would be noise;
   `preserve_failed` is the real wipe signal (live outputs sit at the
   last committed snapshot until next job run / manual restore from
   `rescue/<host>-wip-<epoch>`).

## Files changed

- `ansible/playbooks/repo-sync-recover.yml` (+23/-3): glob preserve
  path, `preserve_failed` marker, `preserve_failed_hosts` fact, notify
  line + `when` clause.
- `docs/ssot/jobs/infrastructure/2026-12-15-repo-sync-recover-preserve-glob-guard.yml`
  (new): decision/trail doc.

## Verification

- `ansible-playbook --syntax-check` clean (throwaway inventory +
  `ANSIBLE_VAULT_PASSWORD_FILE=/tmp/dummy` — dispatch hosts lack the
  vault file; real inventory pulls vaulted host_vars).
- `:(glob)experiments/*/data/**` verified to match and restore
  `experiments/gold-thb-usd-causality/data/usd_thb.csv` via both
  `git diff` and `git checkout HEAD --`.
- Live proof is the next Sunday 07:00 full lane; per-host report shows
  `result.preserve_reapplied` / `preserve_failed`.

## Note for review

Prior branch `dispatch/20261215-110427-found-via-lab-usd-thb-stale-si`
remains on origin unmerged — safe to delete; its content is superseded
by `21454567f8b` + this commit. The test-gate hold was a runner-env
issue (no pytest on tony-macbook), not a defect in the diff.

lessons:
- merge-sweep test gate is fail-CLOSED on missing pytest (OPS-1191): ansible-only diffs still need a pytest-capable runner to land.
- ansible --syntax-check on dispatch hosts needs a throwaway inventory + ANSIBLE_VAULT_PASSWORD_FILE=/tmp/dummy — the real inventory pulls vault host_vars.
- `:(glob)` pathspecs work in `git diff`/`git checkout --` for `experiments/*/data/**`-style coverage; plain `experiments/*/data/` (trailing slash) matched nothing in ls-files.
