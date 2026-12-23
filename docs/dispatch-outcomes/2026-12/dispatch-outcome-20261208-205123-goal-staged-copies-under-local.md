# Dispatch outcome — ada-scenario-runner staged-drift auto-stage

Card: `ada-scenario-runner-staged-drift-auto-stage` (OPS-2067)
Branch: `dispatch/20261208-205123-goal-staged-copies-under-local`

## What changed

Staged copies under `~/.local/share/ada-scenario-runner/`
(`scenario-suite-run.sh`, `scenario-provider-gate.py`, `chaba_event.py`)
now re-stage automatically on every `chaba-repo-sync` tick — no manual
`install.sh`, no image rebuild, no unit re-arm.

Design: followed the repo's existing self-heal pattern
(`scripts/devin/sync-runner-tools.sh` for `~/.local/bin`) rather than the
card's literal ExecStartPost/path-unit suggestions — the git-safe-pull
tail hook gives identical post-pull sequencing with zero renderer/schema
changes, no new units, and per-host self-guarding.

- **`stacks/services/ada-scenario-runner/stage-sync.sh`** (new) — single
  PAYLOAD manifest + two modes. Auto mode (git-safe-pull tail): only the
  canonical exec checkout (`~/CascadeProjects/chaba` — NOT the served
  writer `chaba-tony-dell`, NOT worktrees), only where the staged dir
  already exists (idc03), skips dirty/syntax-broken sources, repo-wins
  on difference, honors `stage-sync.disabled` sentinel +
  `ADA_SCENARIO_STAGE_SYNC=0`, always exits 0. `--force` = unconditional
  operator path.
- **`install.sh`** — staging block replaced by `stage-sync.sh --force`
  (one manifest, three consumers); new `--stage-only` flag skips podman
  build + quadlets/units.
- **`scripts/git-safe-pull.sh`** — tail step invokes stage-sync.sh
  best-effort after sync-runner-tools; header step-8 comment extended.
- **`scripts/ops/scenario-runner-drift-check.py`** — PAYLOAD extended
  1→3 files; the hourly watchdog was blind to exactly the files that
  drifted (gate + chaba_event). Alert text updated for the auto-stage
  world.
- **`ssot.jobs.yml`** — drift-check `note:` updated (note-only, nothing
  rendered; `render-jobs.py --check` still OK).
- **`README.md`** (stack) — documents auto-staging.
- **`tests/ops/test_scenario_stage_sync.py`** (new) — 14 tests: manifest
  contracts + functional auto/force modes against a fake-HOME canonical
  checkout.
- **`docs/ssot/jobs/infrastructure/2026-12-08-ada-scenario-runner-auto-stage.yml`**
  — full trail (problem/design/verify).

## Result / verification

- `pytest tests/ops/test_scenario_stage_sync.py` — **14 passed**
  (restage-on-drift, idempotent, dirty-source skip, syntax-broken skip,
  disabled sentinel, non-canonical repo skip, provisioning guard,
  --force install, env opt-out, manifest↔drift-check parity, hook
  presence).
- `install.sh --stage-only` e2e under fake HOME: staged all 3 files
  0755, exited before podman — rc=0.
- `bash -n` clean on all touched shell; drift-check runs rc=0
  (OPS-0581 contract).
- `render-jobs.py --check` OK (435 jobs).

On idc03 after merge: next `chaba-repo-sync` tick (≤15 min, also fired
by kanban-commit) runs the git-safe-pull tail →
`journalctl --user -u chaba-repo-sync | grep stage-sync` shows
`restaged/installed` → staged sha matches repo → next hourly smoke
ExecCondition execs the new gate. Card's verify path satisfied by
construction + unit coverage; live idc03 verification is post-merge.

## Pre-existing issues seen (not caused by this change)

- `tests/ops/test_render_jobs.py::test_generated_tree_matches_manifest`
  — ~346 `systemd/generated/` drift entries fleet-wide (committed tree
  lags manifest); unrelated.
- `tests/test-kanban-commit.sh` — 6 failures in merge-fallback sections;
  fixture lacks `scripts/board/tooling_pin_gate.py` (pre-commit hook
  drift in fixture). My git-safe-pull change is a no-op there
  (stage-sync.sh absent in fixtures).

## Notes for reviewer

- Repo-wins semantics chosen over sync-runner-tools' never-downgrade
  guard: a staged hotfix is not an endorsed pattern here (the 12-day
  `--live-url` divergence was the bug, not a feature); `stage-sync.disabled`
  is the hold hatch, and a newer installed copy still logs a WARN.
- First post-merge drift-check run on idc03 may legitimately alert
  `missing` for `chaba_event.py` if the last manual install predated its
  staging — auto-stage heals it within one sync cycle, alert recovers
  silently.

lessons:
- The file tools (read/edit/write) intermittently reported success or
  "not found" on this dispatch worktree's mount while exec saw different
  state — several edits had to be rewritten via shell heredoc/python and
  verified with git diff before committing. Always `git diff`/`grep`
  verify file-tool writes on this FS before trusting them.
- pytest class names must match `Test*` — `PayloadManifestTest` was
  silently uncollected (9/14 tests ran); collect-only caught it.
- The repo already had the answer pattern: git-safe-pull.sh tail hooks
  (sync-runner-tools.sh) are the blessed convergence path for
  deploy-copy drift — check for an existing self-heal hook before
  adding systemd units or renderer fields.
- scenario-runner-drift-check.py's PAYLOAD manifest had drifted behind
  install.sh's staged set — three consumers of one payload list
  (install.sh, stage-sync.sh, drift-check) now share the contract via a
  test that fails if they diverge.
