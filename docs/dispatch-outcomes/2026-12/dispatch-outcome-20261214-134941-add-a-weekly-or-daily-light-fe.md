# dispatch outcome — news-feed-health-monitor (attempt 2)

## Result: DEFERRED — no commits (deliberate no-op)

A parallel dispatch on the same card finished first with a stronger
implementation. This attempt independently built, verified, and then
withdrew a competing variant to avoid a guaranteed add/add merge
conflict on `scripts/ada/news-feed-health.py`.

## What happened

- Attempt 1 (`devin-task-25691214-134537` on tony-dell, 13:45) was
  reported "failed: no exit record" at 13:48 but its process kept
  running headless. It implemented `scripts/ada/news-feed-health.py`
  (live RSS/Google-News probe: fetch-error / low-yield / empty-feed /
  zero-streak flags, per-asset source-diversity incl. social share,
  `event_driven` flood-feed handling), declared one weekly job
  (tony_dell Sun 12:30) + rendered systemd units, posted its baseline,
  and committed `72004216` on `dispatch/25691214-134537-...`.
- This attempt (tony-macbook, 13:49) built a different design:
  produced-counts accounting — WP `news` posts per `meta.source_feed`
  (idc03 scope) + `news_headlines_*.jsonl` records per `asset:lang`
  pool (lab scope on tony_dell), dead=0 items ×3 consecutive checks,
  low=<3/wk, per-feed `health` overrides, two weekly jobs. 15 unit
  tests passed; `render-jobs --check` clean; real baselines ran on
  both hosts and posted to the card.
- On discovering the race (~13:57 card comms), I judged attempt-1's
  design the better card fit: it flags broken feeds on the FIRST check
  (done-when literal), distinguishes fetch-error vs empty-feed vs
  low-yield, reuses `news_sentiment.fetch_feed` for faithful usable
  counts, needs one job instead of two, and covers the same
  feeds+lab-queries+diversity spec. Mine measures actual pipeline
  production — complementary, not required.
- Reverted all local changes; worktree is clean. Posted deferral
  comms on the card. Filed follow-up `AUD-2412`
  (`news-feed-health-complement-pipeline-pro-926e0c`) for the one
  signal the probe cannot see: pipeline-side production failures
  (feed alive but WP import / JSONL writes dead).

## Evidence / verification done here

- My variant's real baselines (posted to card before deferral):
  - lab (tony-dell): 6 pools all ok — set/en=3, set/th=29, thb/en=12,
    thb/th=24, xau/en=37, xau/th=9; diversity healthy (top1 9–17%,
    22–30 distinct sources/asset).
  - wp (idc03): 25 feeds; 6 low — notably `gn-fin-set-en`=1 and
    `gn-fin-thb-en`=1 items/7d (the fin feeds behind market-report —
    genuine thin-feed signal, not an artifact; full pagination used,
    31 digest parents excluded).
- Broken-feed demo: fixture JSONL missing thb/set pools → dead flags
  after 3 checks, posted live to the card; `--selftest` flags a
  synthetic broken feed deterministically.
- Attempt-1 verified independently: `pytest tests/ada/test_news_feed_health.py`
  → 10 passed on tony-dell; `py_compile` clean; staged diff = 8 files,
  978 insertions (script, tests, ssot.jobs.yml entry, news-feeds.json
  `event_driven`/`min_weekly` fields, systemd generated units, job
  trail doc `docs/ssot/jobs/monitoring/2026-12-14-news-feed-health-monitor.yml`).

## How to verify the surviving implementation

- Branch `dispatch/25691214-134537-add-a-weekly-or-daily-light-fe`
  (commit `72004216`) merges via the normal dispatch close-out.
- Post-merge install (job card — merged ≠ installed): on tony-dell
  after repo-sync, `python3 scripts/render-jobs.py --host tony_dell
  --ids news-feed-health --install` then confirm
  `systemctl --user list-timers news-feed-health.timer`.
- First live run: `python3 scripts/ada/news-feed-health.py --dry-run`
  on tony-dell; weekly timer Sun 12:30 posts the compact digest to
  card `news-feed-health-monitor`.

## Notes for the reconciler

- Card comms now contain BOTH baselines (mine labelled by scope,
  attempt-1's "31 feeds / 7d — 0 flagged" line) — numbers differ
  slightly by design (live-probe usable counts vs stored-production
  counts); not a contradiction.
- If produced-counts is wanted later, AUD-2412 has the design sketch;
  my variant's script is gone with this worktree but the approach is
  fully described in the card comms + this doc.

lessons:
- "failed: no exit record" dispatches can keep running headless —
  attempt-1 posted comms and committed ~10min after being declared
  dead. Always re-check card comms + remote worktrees for sibling
  sessions before assuming solo ownership of a card.
- Two agents implementing the same script path on parallel dispatch
  branches = guaranteed add/add conflict; the second finisher should
  defer rather than race the merge.
- WP `news` 7d volume exceeds 1000 posts — any REST count must
  paginate past the first page or counts silently truncate (my first
  baseline did; caught by the cap warning, fixed to 30 pages).
- lab JSONL `date` is host-local scoring date, not UTC — window
  cutoffs must use the job host's local date to match.
- Google News RSS 429s on ~20-feed bursts — live-probe health checks
  need per-host throttling + retry (attempt-1's 0.8s GN interval is
  the right pattern; my read-only design avoided the problem entirely).
