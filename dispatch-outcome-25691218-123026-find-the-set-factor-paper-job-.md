# Dispatch outcome — ops-mom6-legs-strip-set-factor-paper

Card: `ops-mom6-legs-strip-set-factor-paper` (OPS-2589)
Branch: `dispatch/25691218-123026-find-the-set-factor-paper-job-`
Commit: `379aec8c80d` — chore(jobs): strip mom6 legs from set-factor-paper — fetch-only (OPS-2589)

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — `set-factor-paper` job
  (tony_dell, daily 07:30): exec reduced from a 4-command chain
  (fetch + 3× `set_pit_factor_paper.py --score mom6`
  insample/oos/oos-liqgate) to fetch-only:
  `fetch_set_pit_stocks.py --refresh`. `name`/`note` rewritten to
  record the RETIRE verdict and the fetch-only role; job id kept for
  unit/timer continuity.
- `systemd/generated/tony_dell/set-factor-paper.{service,timer}` —
  re-rendered via `scripts/render-jobs.py --host tony_dell`
  (ExecStart now fetch-only; Description updated).
- `docs/ssot/generated/jobs.{idc03,tony_dell}.yml` — regenerated via
  `scripts/render-jobs-catalog.py`; also cleared pre-existing catalog
  drift (news-event-feeds/news-event-study/primary-source-boi on
  idc03; primary-source-set/settrade-email-sync/trading-daily-brief/
  trading-daily-reconcile on tony_dell) that jobs-render-drift.py
  was already flagging.
- `docs/ssot/jobs/ops/2026-12-18-set-factor-paper-mom6-strip.yml` —
  trail doc (problem/change/semantics/deployment/verify).

## Live-state findings (tony-dell, verified this session)

- `systemctl --user cat set-factor-paper.{service,timer}` — live unit
  still carries the OLD ExecStart with all 3 mom6 legs (expected:
  pre-merge state). Next elapse: Sat 2026-12-19 ~07:34
  (`systemctl --user list-timers`).
- Activation path post-merge (standard, no dispatch deploy): merge →
  chaba-repo-sync on tony_dell (15-min cadence) →
  ansible-converge-check ~07:20 copies committed manifest +
  daemon-reload (COPY is ungated auto-apply) → Sat 07:34 run is
  fetch-only. Even if converge lagged, one extra mom6 scoring run is
  harmless.
- `vi-scoreboard.py` globs `~/set-eval/paper/{ledger,summary}_*` —
  frozen mom6 ledgers remain listed as last-known state; no breakage.
  `set_pit_factor_paper.py` stays in repo for research reruns.
- No other ssot.jobs.yml job or script invokes `set_pit_factor_paper`
  or `--score mom6` — the stripped legs were the only scheduled
  invocations.

## Verification done

- `python3 scripts/render-jobs.py --check` → OK 512 jobs, 8 hosts
- YAML parse of ssot.jobs.yml → OK; pre-commit SSOT validation +
  ssot-optimize gate passed (stale-buffer warning reviewed — the
  deleted lines ARE the intended mom6-leg removal)
- `pytest tests/ops/test_render_jobs.py tests/ops/test_jobs_render_drift.py`
  → 48 passed
- `systemd-analyze --user verify` on rendered service → clean
- Rendered ExecStart grep: zero `mom6`/`set_pit_factor_paper`
  invocations (only "mom6 legs retired" in Description)

## How to verify after merge

- `grep ExecStart ~/.config/systemd/user/set-factor-paper.service`
  on tony-dell shows fetch-only after the next converge-check run.
- `tail ~/set-eval/paper/cron.log` after Sat 07:34 run shows the
  fetch refresh line and no `set_pit_factor_paper` output.
- `python3 scripts/ops/jobs-render-drift.py` stays green.

lessons:
- render-jobs-catalog.py regenerates ALL host catalogs — running it
  after a jobs.yml edit also flushes unrelated pre-existing drift;
  that's expected and jobs-render-drift.py requires it, but expect
  the diff to be wider than your edit.
- Job cards that only MODIFY an existing active timer don't need new
  install evidence — the standard converge path (merge → repo-sync →
  ansible-converge-check COPY auto-apply) lands ExecStart changes
  before the next elapse; document the path instead of installing
  from the dispatch worktree.
- ssot.jobs.yml pre-commit runs SSOT validation + optimize gate and
  warns (not blocks) on trailing whitespace / IP literals / stale-
  buffer deletions — review warnings, they are mostly pre-existing.
