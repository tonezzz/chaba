# Dispatch outcome — news-sentiment-auto-eval (attempt 3, con01, 2026-12-15)

## What this run did

The card's real work was already done by attempt 1
(`dispatch/20261213-131123-add-a-scheduled-eval-in-the-go`, commit
`5078a5c7b9b`): `sentiment_eval.py` + `score_window.py` refactor +
`ssot.jobs.yml` entry + rendered `news-sentiment-eval.{service,timer}`
(Sun 07:00 tony_dell) + jobs doc. Attempt 1's branch conflicted with
master in `score_window.py` (flow-variant commits OPS-2391/OPS-2290
landed after it), merge-sweep parked the card, Tony answered
"resolve — let devin resolve the conflict and land it". Attempt 2 died
on a provider rate-limit before touching code.

This run cherry-picked `5078a5c7b9b` onto current master
(`c3849946a76`) and resolved everything:

1. **score_window.py conflict** — master's new flow loaders
   (`load_gld_flow`/`load_cot_mmnet`/`build_flow_frame`/`flow_at`)
   kept; `load_sentiment` merged to `load_sentiment(path=None)` with
   `Path(path) if path else Path(SENTIMENT_CSV)` (env override +
   per-asset path arg both preserved); the monthly walk-forward loop
   extracted as `build_predictions(df, cot_s, sent_s, flow=None)` —
   `flow=None` default keeps sentiment_eval.py's 3-arg call working
   (flow variants degenerate to threshold/cotgate bases, which the
   eval doesn't read anyway). `main()` passes `build_flow_frame()`.

2. **jobs-union merge-driver revert (would-have-been data loss)** —
   `scripts/merge-jobs-yaml.py` resolves same-(id,host) divergence as
   *theirs wins* with no merge-base. Cherry-picking the Dec-13 commit
   made "theirs" the OLD job entries, silently reverting master's
   newer `gold-thb-usd-lab` jump_hazard exec+note (OPS-2309/OPS-2340),
   `gold-paper-trade` oos-sm2t15mh730 (OPS-2214), `set-factor-paper`
   PIT-universe rework, `set-stock-screen`, `wp-lane-timeline`,
   `market-news-refresh`. Caught in the staged diff; restored
   `ssot.jobs.yml` from HEAD and re-applied ONLY the two intended
   hunks (gold-thb-usd-lab note sentiment-description update +
   the `news-sentiment-eval` job block).

3. **Pre-existing drift fixed** — `vi-eval-refresh` was declared in
   ssot.jobs.yml (42124b0aa12) without committed rendered units;
   `jobs-render-drift.py` and `test_render_jobs.py::GeneratedTree`
   failed on master. Rendered the missing pair via
   `render-jobs.py --host tony_dell --ids vi-eval-refresh`.

## Verification (all on tony-dell live data, via ssh tony-dell-m2m)

- `/tmp/sent-eval-verify/` copy of the merged `score_window.py` +
  `sentiment_eval.py`, run with the lab `.venv/bin/python` and
  `--data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`:
  - `--dry-run`: 32 JSONL lines across xau/thb/set, all `low_power:true`.
  - real run: appended 32 lines to live `data/sentiment_eval.jsonl`
    (now 60 lines total), rc=0. xau scored_days=7 n_eff=6.5
    (data_end 2026-12-13); thb scored_days=1 (first covered day
    2026-12-13); set still 0 (set.csv data_end 2026-12-11).
- `score_window.py` standalone rerun with `OUT_JSON`/`OUT_PREDS`
  redirected to /tmp: all 9 variant blocks **byte-identical** to the
  live `scored_window.json` produced by master's version in the 06:30
  chain — the refactor is output-neutral against the flow variants.
- `render-jobs.py --check`: OK 499 jobs, 8 hosts.
  `jobs-render-drift.py --repo-only`: 1 ok / 0 fail.
  `pytest tests/ops/test_render_jobs.py tests/ops/test_jobs_render_drift.py`:
  48 passed.

## Result / state

- Branch `dispatch/20261215-110414-add-a-scheduled-eval-in-the-go`,
  3 commits ahead of `origin/master` (`0d11f3695c3` cherry-pick,
  `2e6b54e1a8c` vi-eval units, `326001d17ca` jobs-doc update). Not
  pushed per dispatch rules — merge-sweep lands it.
- Job `news-sentiment-eval`: Sun `*-*-* 07:00:00` tony_dell,
  persistent, 15m timeout, emit_run; reads only untracked
  returns.csv/set.csv + per-asset sentiment CSVs, writes only
  `data/sentiment_eval.jsonl` (gitignored → immune to repo-sync
  stomps). Clear of the 06:30 chain and 07:15+ paper-trade timers.
- Low-power guard live: every line `low_power:true` while
  `n_eff_days < 60` (AR(1) discount, rho clipped [0,0.95]); Wilson 90%
  CI + binomial p-values emitted where `score_window.score` computes
  them; no verdicts.
- **Missed slot**: Sun 2026-12-14 passed while the branch sat in
  merge-conflict. Next scheduled run: **Sun 2026-12-20 ~07:00–07:05**,
  contingent on merge → chaba-repo-sync → jobs-units-converge /
  render-jobs --install reaching tony-dell's exec checkout.
- **Card gap**: `auto_done_when` is null — per dispatch rails the card
  lacks install-evidence checks (file_exists on committed timer +
  service_active + first-run rc=0). kanban-act will hold it in review
  until the timer is actually active; tracked manually in the jobs
  doc followups.

## How to verify

- `git log origin/master..HEAD` on the dispatch branch; diff of
  `experiments/gold-thb-usd-causality/score_window.py` shows
  `build_predictions(df, cot_s, sent_s, flow=None)` + parametrized
  `load_sentiment(path=None)`.
- On tony-dell after merge+sync: `systemctl --user list-timers
  news-sentiment-eval.timer`; `tail
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/sentiment_eval.jsonl`;
  `journalctl --user -u news-sentiment-eval.service` after Sunday
  07:00.
- Pre-merge equivalent already verified: the /tmp run above (commands
  in this doc's Verification section).

lessons:
- merge-jobs-yaml (jobs-union driver) has NO merge-base: same-(id,host)
  divergence resolves theirs-wins — safe for safe-pull rebase races,
  DANGEROUS for cherry-picking/rebasing an old commit that touches
  ssot.jobs.yml: it reverts every job entry newer than the picked
  commit. Re-base the file on HEAD and re-apply only intended hunks.
- score_window.py gained flow variants (build_flow_frame/flow_at,
  OPS-2391) after the first dispatch — build_predictions() needs a
  `flow=None` param or flow_at() hits an undefined name; sentiment_eval
  callers stay compatible via the default.
- Dispatch worktrees on con01 have no live lab data — verify eval
  scripts via `ssh tony-dell-m2m`, copy .py files to /tmp, symlink
  `data ->` the live data dir, run with the lab `.venv/bin/python` and
  `--data-dir`; score_window.py standalone needs the data symlink
  (ROOT is `Path(__file__).parent`, not cwd) or OUT_JSON/OUT_PREDS
  envs to avoid touching live artifacts.
- vi-eval-refresh units were declared-but-never-rendered on master
  (pre-existing drift, now fixed in this branch) — check
  jobs-render-drift.py --repo-only before assuming a red test is yours.
