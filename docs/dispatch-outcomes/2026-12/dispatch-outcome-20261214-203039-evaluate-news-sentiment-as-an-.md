# Dispatch outcome — god-news-event-overlay (attempt 3, task 203039)

## What this run did

**No re-run of the eval — the work was already complete and is carried
on this branch.** Attempt-2's run (`devin-task-20261214-200005-…`,
exit_code=0) finished the full evaluation at 20:08 and committed
`1651fe04220` (rebased copy of its `73732616ec6`): report + raw JSON +
jobs/lab decision record + `sentiment_overlay_eval.py`. Its merge was
then held twice over:

1. **tony-macbook test gate fail-closed** — runner-agent's local
   `close_out` runs the chaba pytest smoke set in the merged worktree;
   tony-macbook has no pytest-capable interpreter (no checkout `.venv`,
   system python3 lacks pytest, and runner-agent's systemd PATH does
   not include `~/.local/bin` so the uv fallback never resolves).
   Result: `test gate failed — merge held: pytest unavailable — no test
   evidence` → `merge_pending`.
2. **merge-sweep verified gate read stale exit evidence** — the
   200005 run was an OPS-1071 zombie-claim restart whose finish report
   never posted; at 20:32 merge-sweep probed while this card's
   `action.task_id` already pointed at the NEW task (203039, still
   running, no exit_code yet) and fell back to card comms, where the
   newest `finished` line was still attempt-1's
   `finished (failed): exit=1` → "unit did not exit 0 (finish report
   exit=1) — unmerged partial work isn't auto-merged" → attempt limit.

## What I verified this run

- Branch `dispatch/20261214-203039-…` HEAD `1651fe04220` contains all
  five deliverable files; `git merge-tree` vs `origin/master` shows
  **zero conflicts** (pure additions).
- `docs/reports/news-sentiment-overlay-eval-2026-12-14.md` — verdict
  **context-only**: (a) sentiment→forward-vol weak-positive for xau
  (+20-25%, p≤1e-5, symmetric) and set abs-neg tail (+17-35%), thb
  weak, mai null; (b) divergence→reversal mixed (thb two-sided,
  mai up_bear strong, set null, xau untestable); (c) gates null —
  MAI `divgate_sent_nonneg` +7.6pp is post-hoc single-variant watch
  item, sector-mom12 gate never binds. Done-when satisfied: report +
  verdict delivered; no God status earned → no registry/wiki change
  required (decision record yml committed instead).
- JSON results parse; `sentiment_overlay_eval.py` passes `py_compile`.
- Merge path de-risked: merge-sweep's `merge_strict` (idc03) does
  **not** run the pytest gate — only the runner-local `close_out`
  does — and idc03's served checkout `~/CascadeProjects/chaba-tony-dell`
  `.venv` has pytest+yaml regardless.

## How to verify

- After this unit exits 0: runner-agent posts finish (exit_code=0 in
  `~/.local/share/devin-dispatch/tasks/20261214-203039-…/`), pushes
  `dispatch/20261214-203039-…` to origin, local close_out will likely
  hold on the same tony-macbook pytest gap → `merge_pending`; the next
  merge-sweep pass (~15 min) probes exit_code over ssh, sees produced
  work + head on origin, and lands it via `merge_strict`.
- Card comms carry the full trail; report at
  `docs/reports/news-sentiment-overlay-eval-2026-12-14.md`.

lessons:
- A dispatch "attempt" can succeed while its merge fails for infra
  reasons unrelated to the work — check card comms for a prior
  `finished (ok)`/DONE post before re-running an eval; the deliverable
  may already sit on a stranded `dispatch/*` branch.
- tony-macbook has NO pytest anywhere the chaba merge gate can reach
  (no checkout venvs; runner-agent's systemd PATH lacks
  `~/.local/bin` so the uv fallback is dead there) — every dispatch
  merge attempted locally on this host holds 'pytest unavailable';
  merges still land via merge-sweep on idc03 (merge_strict has no
  test gate).
- merge-sweep's verified gate resolves exit evidence by
  `action.task_id` — a zombie-restart card whose finish report was
  lost falls back to the newest 'finished' comms line, which can be a
  STALE prior-attempt failure and burn the attempt limit on good work.
- `git merge-tree <base> HEAD origin/master` (or checking the diff is
  pure additions) is a cheap pre-finish merge-cleanliness check.
