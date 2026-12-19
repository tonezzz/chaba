# Dispatch outcome — market-sentiment MDDB history

Card: mddb-market-sentiment-doc-is-rolling-1-d-c5888d
Branch: dispatch/20261220-030428-extend-the-publish-path-news-s (commit 2d1e76ecfb4)

## What changed

`experiments/gold-thb-usd-causality/news_sentiment.py`:

- `publish_sentiment()` is unchanged for the rolling doc — the first
  `/v1/add` of `ada-cms-automation/market-sentiment` is byte-identical,
  so the CMS page contract holds.
- After it, `publish_sentiment()` calls new `publish_sentiment_history()`
  which upserts `market-sentiment-YYYY-MM-DD` in the same collection —
  one immutable doc per date (same-day re-run refreshes only that day).
- History body: `{date, published_at, partial?, <asset>:{score,n,scorer}}`
  for ONLY the assets scored this run — no merge of carried-over assets
  (that would fabricate the day's values); subset runs set `partial:true`.
- Meta: `kind=sentiment-history`, `series=market-sentiment`,
  `history_date=[YYYY-MM-DD]`, `slug=key`, `attribute=sentiment`,
  `subject=market-report`, `last_verified=date` — retrievable via
  `/v1/search` `filter: {"history_date": {"gte": ..., "lte": ...}}`
  (server-side MetaFilter, mddb >= 2.18; ops in/prefix/contains/gt/gte/
  lt/lte/not/exists per scripts/ada/sync-ada-memory-to-mddb.py).
- Failure semantics unchanged: whole publish stays inside the existing
  best-effort try in `main()` — MDDB errors warn on stderr, never fail
  the lab chain.

`tests/ada/test_market_news_sentiment.py`: updated the two existing
publish tests for the second `add` call and added
`test_history_doc_key_is_per_date`. 12/12 pass.

Trail doc: `docs/ssot/jobs/lab/2026-12-20-market-sentiment-mddb-history.yml`.

## Verification

- Unit: `python3 -m pytest tests/ada/test_market_news_sentiment.py` — 12 pass.
- Live MDDB roundtrip: ATTEMPTED but blocked — mddb-cms :11027 was in
  the known wedge class during this session (~03:00 +07): `/v1/search`
  and `/v1/add` both timed out repeatedly (earlier `/v1/search` and
  `/v1/vector-stats` succeeded; vector-stats showed embed queue depth
  ~156, not saturated — handler-side stall). cms-wedge-watchdog on
  idc03 owns detection/gated restart for this class.
- Housekeeping note: two smoke `/v1/add` probes for key
  `smoke-test-delete-me` in ada-cms-automation timed out client-side;
  the server may have completed them — if the doc exists after the
  wedge clears, delete it (`POST /v1/delete
  {"collection":"ada-cms-automation","key":"smoke-test-delete-me","lang":"en"}`).

## Done-when status

"After two consecutive daily runs, both days retrievable from MDDB
without local files" — mechanism implemented and unit-verified; the
literal two-day accumulation can only occur after merge ->
chaba-repo-sync on tony-dell -> the next two scheduled runs. First
history docs will appear as `market-sentiment-<date>` keys; verify with
the filter query above.

spec_coverage:
  - item: "Extend publish path (publish_sentiment or sibling) to append each day's per-asset scores to an append-only store"
    status: done
    note: "publish_sentiment_history() upserts market-sentiment-YYYY-MM-DD per run; prior days untouched"
  - item: "Store option: second MDDB doc market-sentiment-history OR one doc per date market-sentiment-YYYY-MM-DD OR meta-indexed entries searchable by date"
    status: done
    note: "chose one doc per date + meta history_date/series/kind for /v1/search date-range filter"
  - item: "Keep existing market-sentiment doc unchanged for the CMS page"
    status: done
    note: "first /v1/add payload identical; tests assert key/payload; market-news-update.py untouched"
  - item: "Consumers: sentiment_overlay_eval re-test, market-report page history sparkline"
    status: partial
    note: "store + retrieval contract delivered; consumer wiring (sparkline, eval re-test) is follow-up work not in this dispatch's code scope"
  - item: "Done-when: after two consecutive daily runs, both days retrievable from MDDB without local files"
    status: partial
    note: "blocked on merge+deploy+two real runs; live MDDB was wedged this session so even a manual roundtrip couldn't be verified — mechanism is unit-tested and uses the proven add path"

lessons:
  - mddb-cms :11027 can wedge with /v1/search AND /v1/add both timing out while /health and /v1/vector-stats still answer — health-green does not mean writable; check vector-stats queue depth and expect cms-wedge-watchdog to own restart.
  - /v1/search supports server-side meta `filter` with ops in/prefix/contains/gt/gte/lt/lte/not/exists (mddb >=2.18) — date-indexed doc series should carry a dedicated meta date field (history_date) rather than relying on key parsing.
  - pytest gate in pre-commit has a 15s budget and warns-not-blocks — tests/ada suite exceeds it; run pytest manually before finishing.
