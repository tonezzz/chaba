# dispatch outcome — merge-revert-fix-loss-detector (attempt 3, idc02)

## What this run delivered

The card's spec deliverable — option (c), the "fix-guard" CI check —
plus its scheduled wiring. Prior attempts on this card already fixed
the underlying reverter (jobs-union merge driver 3-way arbitration
`d476292b1f6`, rendered-manifest re-converge, verified live 19:40);
this run built the detection layer the spec actually asks for.

- `scripts/ops/fix-guard.py` — scans first-parent merges on
  `origin/master` (24h window, best-effort fetch first). For each
  merge M: collects P1-side commits (`rev-list P1 ^P2..Pn`, window +
  scoped pathspecs), keeps fix-subject commits (FIX_RE), extracts the
  `+` lines they added in scoped non-generated files, filters to lines
  still present in P1's tree, and flags any absent from M's tree.
  Scope: `docs/ssot/infrastructure/ssot.jobs.yml`, `scripts/`,
  `ansible/`; excludes `*/generated/*`, `node_modules`,
  `__pycache__`, `*.min.js/.min.css/.pyc`.
- Board reporting (converge-check pattern): digest card
  `merge-fix-guard` (review/triage), per-dropped-line sha1 dedupe in
  `~/.local/state/fix-guard.json`, incident comments name merge sha +
  file + dropped lines + fix commits + still-missing-on-tip status;
  auto-closes when window clean or all lines restored on tip. rc=1
  only when new findings post.
- Job `fix-guard` declared in `ssot.jobs.yml` (idc03, systemd, every
  30min, served checkout `chaba-tony-dell` like merge-sweep,
  `condition_path` until the script lands post-merge, `emit_run`).
  Rendered `systemd/generated/idc03/fix-guard.{service,timer}`,
  regenerated `docs/ssot/generated/jobs.idc03.yml`, registered
  `audit.fix-guard` in `ssot.quality.yml`.
- Trail doc: `docs/ssot/jobs/ops/2026-12-19-merge-fix-guard.yml`.
- Tests: `tests/ops/test_fix_guard.py` — 10 tests, all pass.

## Verification

- Retroactive proof on the real incident: `--window-hours 30
  --no-board --json` flags merge `9172b0a0ed9` dropping 3 unique lines
  added by fix `d7d3a0e2514` in `ssot.jobs.yml`
  (`still_missing_tip: 0` — correctly marked restored). ~8s per 24h
  scan; only that one finding across ~30h of merges — no false
  positives on the day's dispatch-merge churn.
- Live board path: full board-mode run created `merge-fix-guard` in
  review/triage and posted the incident comment (GET /card confirms).
- `python3 -m pytest tests/ops/test_fix_guard.py` — 10 passed.
- `render-jobs.py --check` OK (556 jobs); `jobs-render-drift.py
  --repo-only` → 1 ok, 0 fail; all touched YAML parses; pre-commit SSOT
  validation + ssot-optimize gate passed.

## Spec coverage

```yaml
spec_coverage:
  - item: "(c) 'fix-guard' CI check: for each merge commit M with parents P1,P2 verify every line added by P1-side fix commits in the last 24h still exists in M's tree"
    status: done
    note: "scripts/ops/fix-guard.py analyze() — verified live against incident merge 9172b0a0ed9"
  - item: "for non-generated files"
    status: done
    note: "is_scoped() excludes */generated/*, node_modules, __pycache__, *.min.js/.min.css/*.pyc — test_generated_path_excluded"
  - item: "reports to board"
    status: done
    note: "digest card merge-fix-guard via board-api /card + /comment, state-deduped; verified live (card exists, incident comment posted)"
  - item: "Start with (c) scoped to ssot.jobs.yml + scripts/ + ansible/ (merge-hot paths)"
    status: done
    note: "SCOPED_PATHSPECS = ssot.jobs.yml + scripts + ansible; scheduled as job fix-guard on idc03 every 30min"
  - item: "(a) pre-push hook on master / (b) extend merge-sweep/kanban-commit"
    status: not-done
    note: "spec says 'Start with (c)' — alternatives explicitly deferred; (b) remains a possible follow-up (inline warning vs scheduled detection)"
```

## Deployment note (job card — merged is NOT done)

`fix-guard.timer` is declared + rendered but NOT installed — dispatch
close-out does not install units. Post-merge on idc03:
`python3 scripts/render-jobs.py --host idc03 --ids fix-guard
--install` (or jobs-units-converge/deploy-window). Until then
`ConditionPathExists` skips the unit silently once installed; the
script itself lands via the normal pull. This card's done-when has no
`service_active` check, so kanban-act may hold it in review — the
install evidence above is the remaining step.

## Known limitations

- Fix-commit detection is a subject-regex heuristic — a fix committed
  without a fix-ish subject is invisible unless run with
  `--all-commits` (more false positives). Widen FIX_RE if misses show.
- Set-membership line check: a dropped `}`/short line only flags if NO
  identical line remains in the file — deliberate spec semantics,
  errs toward fewer false positives.
- idc03's first scheduled run has a fresh state file and may re-post
  the already-resolved 9172b0a0ed9 incident once; the card then
  auto-closes on the next clean pass (verified behavior, by design).

## Lessons

- `git log --no-walk=unsorted --format=%H%x09%s <shas>` batches subject
  lookups — per-commit `git show -s` would be hundreds of subprocess
  calls per merge.
- `git merge --no-ff --no-commit` exits rc=1 on conflict but still
  leaves a resolvable index — test fixtures must tolerate rc∈{0,1} and
  resolve via `checkout <side> -- <path>` / `checkout --ours` only on
  `diff-filter=U` paths (--ours fails on cleanly-merged paths).
- The detector's per-merge `rev-list P1 ^P2` correctly includes fixes
  that landed via earlier dispatch merges (not just first-parent
  commits) — first-parent-only rev-list would miss them.
- ssot.jobs.yml trailing-whitespace + IP-literal pre-commit warnings
  are pre-existing file-wide noise, not per-diff — check `git diff`
  added-lines specifically before "fixing" them.
