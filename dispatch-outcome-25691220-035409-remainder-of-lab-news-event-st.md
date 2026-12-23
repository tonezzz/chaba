# Dispatch outcome — lab-news-event-stock-study-spec-gap (screens-harness eval of news-event CAR hypotheses)

**Session:** devin-task-25691220-035409 on tony-dell · **Branch:** `dispatch/25691220-035409-remainder-of-lab-news-event-st` · **Commit:** `959304ac7c6`

## What happened

The uncovered spec item was "register hypotheses in idea-register.yml, eval via screens harness, survivors feed set_stock_screen/overlay gates". Prior dispatch 25691220-033240 had registered both hypotheses but evaluated them only through the dedicated event-study scripts, marking the item partial ("CAR hypotheses do not fit run_screen.py plugins"). This run closed the gap for real: the harness's `subprocess` plugin family exists precisely to wrap bespoke research scripts, so the fix was two new output parsers — not a workaround.

## What changed (commit 959304ac7c6)

- `experiments/gold-thb-usd-causality/screens/plugins.py`
  - `plugin_subprocess` command/cwd now expand `{repo}` and `{lab}` placeholders (ctx already carried them).
  - New parsers `news_event_es_cells` (reads `news_event_study_{th,us}.csv` → one cell per market×basket×window sign_hit) and `event_news_study_json` (reads `event_news_study.json` hypotheses → per-test cells: spearman→t transform, sign_agree binom, placebo boot_p).
  - `_NEVER_SURVIVE` disqualifies the two cells the 2026-12-18 report proved non-evidential: `c_informed/pre_n_vs_day0_n` (chatter-vs-chatter, not an outcome test) and `d_placebo/pre_n` (tautological for event-targeted fetches).
- `screens/hypotheses/news-event-promoted-car-signhit.yml` + `news-event-chatter-car-window.yml` — configs linked from the register entries' `screens:` fields.
- `screens/runs/*.json` — two committed run records (status=ok).
- `docs/ssot/idea-register.yml` — screens refs + 2026-12-20 findings on both entries; `experiment_counts.news-event-study` 48~ → 95~ tests.
- `docs/ssot/jobs/experiments/2026-12-20-news-event-screens-harness.yml` — trail doc.
- `screens/README.md` — documented the new parsers/placeholders.

## Eval results (both through run_screen.py)

- **news-event-promoted-car**: 27 basket×window cells, **0 survivors**. Pooled sign_hit 0.744 (32/43) but every cell n<10 — underpowered by design at 5 promoted events (hypothesis needs ~30; monthly rescore accumulates). Stage stays `screening`.
- **news-event-chatter-car**: 20 cells, **0 survivors** at n_scored=26 on the canonical RSS pool. The script's verdict string reads "weak-positive" but is an artifact — driven by a disqualified n=6 `post_slope_vs_car_p20` correlation and the tautological `d_placebo/pre_n` leg; every honest CAR-side cell is null. `verdict-dead` stands.

**0 survivors → nothing wired into `set_stock_screen`/overlay gates** — there is nothing to feed.

## Side finding (carded OPS-2807 `lab-gdelt-pool-merge-stranded`)

The +9,246 GDELT-backfilled candidates from lab-gdelt-news-backfill (2026-12-18) were merged into a dispatch worktree's gitignored `news_candidates.jsonl` on tony-dell; that worktree was cleaned up and the merge never reached the canonical store. Verified: idc03 served checkout pool and `GET /news-candidates?state=all` show ~10.1k candidates, not ~16.7k — the n=46 verdict run is not reproducible from canonical data.

## How to verify

- `git show 959304ac7c6` — parsers, configs, run records, register updates, trail doc.
- `python3 scripts/idea-status.py` — `news-event-study: 95~ tests +2 harness runs`.
- `cd experiments/gold-thb-usd-causality/screens && python3 run_screen.py --list` — 4 configs; re-run any `news-event-*.yml` on a host with `experiments/fdi-sector-impact/data` panels.

spec_coverage:
  - item: "register hypotheses in idea-register.yml"
    status: done
    note: "both entries (news-event-chatter-car verdict-dead, news-event-promoted-car screening) on master since 463452c0cb0; this commit adds screens refs + findings"
  - item: "eval via screens harness"
    status: done
    note: "two new subprocess parsers + hypothesis configs; both evals executed through run_screen.py — runs/news-event-{promoted-car-signhit,chatter-car-window}-*.json committed, status=ok"
  - item: "survivors feed set_stock_screen/overlay gates"
    status: done
    note: "0 survivors across 47 cells — nothing to feed; verified no survivor cells in both run records"

lessons:
  - CAR/event-study hypotheses DO fit run_screen.py — via the subprocess plugin's parser registry, not builtin plugins; the prior "does not fit" note was wrong.
  - SUBPROCESS_PARSERS is a module-level dict — parser functions must be defined BEFORE it or import fails with NameError.
  - GDELT-backfill merge lived only in a deleted dispatch worktree's gitignored data/ — canonical pool is ~10.1k not ~16.7k; carded OPS-2807.
  - event_news_study.py's own verdict string can read "weak-positive" on artifacts (n=6 correlation + tautological placebo leg) — parser-level semantic disqualifiers are needed, not just p-value gates.
