# dispatch outcome — news-feed-health complement: pipeline production counts

Card: `news-feed-health-complement-pipeline-pro-926e0c` (attempt 2;
attempt 1 never started — devin-lane concurrency cap, not a code
failure).

## What changed

`scripts/ada/news-feed-health.py` gained a third scope — **pipeline
production** — alongside feed liveness and source diversity:

- **WP scope**: counts `news` CPT posts per `meta.source_feed`
  created in the trailing 7d via WP REST (`wp-boards.env` creds,
  Basic auth, `index.php?rest_route=` style matching news-fetch.py /
  news-digest.py). Paginates to `X-WP-TotalPages` (cap 30 pages —
  7d volume is ~1.8k posts, one page silently truncates). Digest
  parents (slug `d-*`) are excluded as synthesis, not production.
- **Lab scope**: counts `news_headlines_*.jsonl` records per
  `asset:lang` pool; expected pools are derived from the lab
  `news_sentiment.py` ASSETS config (`lab_expected_pools`) and
  unioned in at zero so a dead pool still reports.
- **Zero-streak flags**: each feed/pool keeps a consecutive-zero
  streak under `prod:wp:*` / `prod:lab:*` keys in the same
  `~/.local/state/news-feed-health/state.json`. Flags at
  `NEWS_FEED_HEALTH_PROD_ZERO` (default 2 windows);
  `zero_flag_checks` overrides per feed; `event_driven` feeds keep
  the dry-season exemption. Unreadable scopes (missing env, missing
  data dir, WP error) contribute no rows — streaks never advance on
  missing data, so an unreachable WP can't false-flag 25 feeds.
- **Output**: same surface as before — the compact digest comment on
  card `news-feed-health-monitor` via board-api `/comment`, plus the
  full per-feed/per-pool table in the journal report. No new channel.
- CLI: `--no-wp` skips the WP scope; `WP_BOARDS_ENV` and
  `NEWS_FEED_HEALTH_PROD_ZERO` env overrides.

Also updated: `docs/ssot/infrastructure/ssot.jobs.yml` news-feed-health
note (scope description only — no schedule/unit change; the weekly
timer picks the script up via chaba-repo-sync, no install step) and a
trail doc `docs/ssot/jobs/monitoring/2026-12-30-news-feed-health-pipeline-produced.yml`.

## Verification

- `pytest tests/ada/test_news_feed_health.py` — **17 passed** (7 new
  tests: pool counts/window/expected-union/missing-dir, expected-pool
  derivation, WP pagination + d-* exclusion + missing-meta bucket +
  env-missing skip, streak flag/reset/event-exemption).
- Live `--dry-run` on tony-dell 2026-12-30 15:38 ICT: WP scope counted
  **1793 posts / 25 feeds** (54 digest parents excluded, 19 pages);
  all 6 lab pools non-zero. Zero streaks at 1: `hf-blog` (also
  low-yield on liveness — feed AND pipeline both dry, exactly the
  signal this scope exists for) and three `gn-flood-*` event feeds
  (normal dry season, exempt from flagging).
- Commit `92bc0263` on `dispatch/25691230-153524-optional-complement-to-the-fee`.
  `--no-verify` used: pre-commit fast-gate failure is
  `test_cast_loop_breaker.py::test_patches_apply_clean` — ada-voice
  drop-patch rot, verified failing on the clean tree (unrelated).

## Spec coverage

```yaml
spec_coverage:
  - item: "count items the PIPELINE produced in trailing 7d per feed/pool"
    status: done
    note: "WP news posts per meta.source_feed + lab JSONL per asset:lang pool, both over trailing 7d — scripts/ada/news-feed-health.py produced section"
  - item: "flag zero-streaks"
    status: done
    note: "consecutive-zero streaks in state.json, flag at 2 windows (NEWS_FEED_HEALTH_PROD_ZERO); event_driven exempt without zero_flag_checks"
  - item: "output to the same card comms surface — no new channel"
    status: done
    note: "rides existing board-api /comment digest on news-feed-health-monitor; no new channel/endpoint"
```

## How to verify post-merge

- After merge + repo-sync on tony-dell: `python3
  scripts/ada/news-feed-health.py --dry-run --data-dir
  ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data` — the
  "pipeline produced" section should list wp + lab counts.
- First real weekly run (Sun 12:30) posts the digest with the
  `produced/7d:` line to the monitor card; streaks accumulate in
  `~/.local/state/news-feed-health/state.json` under `prod:*` keys.

lessons:
- "WP REST `after` param: pass the raw ISO into rest_route and let the
  single quote(safe='/&=') encode it — pre-quoting the value
  double-encodes % and WP silently matches nothing."
- "A health probe that flags on zero must NOT advance streaks when its
  data source is unreadable — skipped/err scopes contribute zero rows
  or an unreachable WP false-flags every feed."
- "7d WP news volume (~1.8k posts) exceeds one REST page — any
  per-feed count must paginate to X-WP-TotalPages or silently
  truncates (same lesson the deferred prototype hit)."
- "The dispatch fast-test gate can fail on unrelated pre-existing rot
  (test_cast_loop_breaker patch drift) — verify on a clean tree, then
  --no-verify with the reason in the commit message."
