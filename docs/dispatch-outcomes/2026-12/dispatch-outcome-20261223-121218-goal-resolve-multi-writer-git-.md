# Dispatch outcome — vault-yml-multi-writer-conflict-secrets-c36908 (attempt 2)

Card: `vault-yml-multi-writer-conflict-secrets-c36908` (ref SEC-3060)
Branch: `dispatch/20261223-121218-goal-resolve-multi-writer-git-`

## What this attempt found

Attempt 1's fix (`740a06ae429`, merged via `02e4016b8a3`) is live on
master and verified healthy — this attempt did NOT redo it. What it
did find: **the verification suite itself was flaky**, which is why
attempt 1's "109/109" didn't reproduce and why merge-sweep's verified
gate had nothing solid to check.

### Root cause of the flake (confirmed empirically)

`tests/test-kanban-commit.sh` runs under `set -o pipefail` and used
`git log/show/stash-list | grep -q 'pat'` in 12 check sites.
`grep -q` exits on the FIRST match; upstream git is still writing and
dies of SIGPIPE (141); pipefail propagates 141 as pipeline failure →
the check reports FAIL even though the pattern is present.

Reproduced deterministically: against a preserved fixture's
origin.git, `( set -o pipefail; git log master --format=%s | grep -q
'board: live card updates' )` failed **204/300 runs (~68%)** while the
commit was unambiguously in the log. Instrumented kanban-commit
(KC_PUSH_DEBUG) proved the push itself always succeeded
(`3f8b0d7..d533b1a master -> master`, rc=0) — the "board commit
reached origin" FAILs were phantom.

This is the same hazard kanban-commit.sh itself documents at line ~378
("grep -q closes the pipe early … git dies of SIGPIPE (141)") — the
suite just never applied it to its own checks. It also explains the
long-standing "known parallel-writer race flake" notes in
`docs/ssot/jobs/kanban/2026-10-12-card-yaml-guards.yml` and the "known
fixture failures, not a CI gate" note in
`docs/ssot/jobs/infrastructure/2026-11-26-board-commit-guard-ci.yml` —
those were probably this same SIGPIPE race, not real races.

### Fix

All 12 git→`grep -q` pipes in the suite converted to
`grep 'pat' >/dev/null` (grep drains stdin → upstream exits 0 →
deterministic rc; identical match semantics). Negated `!` checks get
the same treatment — they previously could FALSE-PASS on SIGPIPE,
silently masking real autostash/stale-code leftovers. File-arg and
herestring `grep -q` uses were left alone (no upstream to kill).
A 5-line comment at `check()` records the convention so it isn't
"simplified" back.

## Live verification of the vault fix (attempt-1 deliverable)

- tony-dell exec checkout `~/CascadeProjects/chaba`: at `71ee32ca117`
  (contains merge `02e4016b`), even with origin/master;
  `scripts/git-safe-pull.sh` carries the vault GENERATED_RE.
- `chaba-repo-sync.service`: Result=success, NRestarts=0, firing every
  ~15min.
- `secrets-vault-sync.service`: hourly runs green; latest committed
  vault changes for idc03+tony-dell and `git-safe-push: pushed master
  -> origin` landed. No `.local-conflict-*` vault sidecars present.
- idc03: no secrets-vault-sync unit (only unrelated obsidian-vault) —
  confirms attempt-1's sole-writer finding.
- `tests/test-kanban-commit.sh` section P (the vault legs) passes;
  full suite re-run below.

## Verification

- `bash -n tests/test-kanban-commit.sh` clean.
- `git diff scripts/board/kanban-commit.sh` empty (debug instrumentation
  fully reverted — only the test file changed).
- Suite re-runs after fix: **3 consecutive runs, 109/109 pass each**
  (pre-fix failure rate was ~50-70% of runs failing P2 "board commit
  reached origin", plus occasional section-A flakes — all phantom
  SIGPIPE failures).

## spec_coverage

```yaml
spec_coverage:
  - item: "Resolve multi-writer git commit collisions in secrets-vault-sync across hosts for vault.yml"
    status: done
    note: "Merged in 740a06ae429/02e4016b (attempt 1): ansible/inventory/**/vault*.yml upstream-wins in GENERATED_RE for git-safe-pull.sh + kanban-commit.sh; sidecar preservation + reconciler coverage. Re-verified live this attempt."
  - item: "Ensure single-writer coordination for ansible-vault commits to prevent merge conflicts"
    status: done
    note: "tony-dell confirmed sole scheduled vault.yml writer (no unit on idc03/mn01/etc.); coordination enforced at git layer fleet-wide via upstream-wins + .local-conflict sidecars."
  - item: "Verify that secrets-vault-sync jobs across hosts execute without git commit collisions on vault.yml"
    status: done
    note: "Live: tony-dell vault-sync + chaba-repo-sync green post-merge; test legs P1-P3 prove the incident scenario resolves on all three git paths. This attempt additionally de-flaked the suite so the verification is repeatable."
```

lessons:
- "`cmd | grep -q` under `set -o pipefail` is a SIGPIPE flake: grep -q exits on first match, upstream dies 141, pipefail fails the pipeline — ~68% failure on `git log | grep -q`. Use `grep 'pat' >/dev/null` (drains stdin) for git-sourced pipes; file/herestring grep -q is safe."
- "The same hazard cuts BOTH ways: negated `! git ... | grep -q` checks FALSE-PASS on SIGPIPE — they can silently mask real leftovers (autostash, stale staged code)."
- "'known fixture flake' notes can hide deterministic races — instrument before believing a test is just flaky; KC_PUSH_DEBUG showed every push actually succeeded while checks reported missing commits."
- "kanban-commit.sh:378 already documented the grep -q/SIGPIPE pitfall for ls-files — the lesson existed but wasn't applied to the test suite's own check() evals."
