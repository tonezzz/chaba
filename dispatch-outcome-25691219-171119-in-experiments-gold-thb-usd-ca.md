# Dispatch outcome — news-sentiment-py-rss-429s-silently-drop-dab237

## Result: no-op (already done upstream)

This card was already implemented, merged, and auto-closed by an earlier
dispatch (task `25691219-143933`, commit `fde7f44a718`, merged to master as
`235460dd`, verified by merge-sweep at 2026-12-19 14:50). This worktree's
HEAD contains that merge (`git merge-base --is-ancestor 235460dd HEAD` =
true), so the spec is satisfied with zero new commits.

## What was verified in this session

`experiments/gold-thb-usd-causality/news_sentiment.py` contains the full
fetch-resilience layer:

1. **Retry** — `fetch_headlines_retry()` wraps `fetch_headlines` per
   asset: initial try + 3 retries with `FETCH_RETRY_DELAYS = (5, 20, 60)`
   base backoff plus ±25% jitter. `_retryable_fetch_error()` retries only
   HTTP 429/500/502/503/504 and transport errors (URLError, TimeoutError,
   ConnectionError, RemoteDisconnected, IncompleteRead); other 4xx and
   parse failures raise immediately.
2. **Stagger** — `FETCH_STAGGER_S = (2.0, 5.0)` uniform sleep between
   asset fetches in `main()`, plus `FEED_GAP_S = 1.0` between an asset's
   two RSS feeds inside `fetch_headlines`.
3. **Alerting** — every non-dry run rewrites
   `data/news_sentiment_fetch_status.json` (per-run fetch-health
   sentinel); on persistent failure `emit_fetch_alert()` posts ONE
   chaba-admin warn event (`severity=warn`, `requires_response=True`)
   via `scripts/ada/chaba_event.py` — the same lane the ops watchdogs
   use — so the miss reaches monitoring even though the job exits 0.
4. **Constraints** — CSV schema (`date,score,n_headlines`) and both
   scorers (lexicon/LLM) untouched; `py_compile` clean.

## Verification performed

- Simulated `_retryable_fetch_error` classification in-process: 429 and
  503 → retryable; 404/403 → fail-fast; URLError/TimeoutError/
  ConnectionResetError/RemoteDisconnected → retryable; ValueError →
  fail-fast. All 9 cases correct.
- `scripts/ada/chaba_event.py` present in worktree (the alert sink).
- Card comms updated with `no-op:` line per dispatch rails.

## How to verify

- `git log --oneline -1 -- experiments/gold-thb-usd-causality/news_sentiment.py`
  → `fde7f44a718` (merged via `235460dd`).
- `grep -n "fetch_headlines_retry\|FETCH_RETRY_DELAYS\|emit_fetch_alert\|
  write_fetch_status" experiments/gold-thb-usd-causality/news_sentiment.py`.
- Next real 429 day: `data/news_sentiment_fetch_status.json` on
  tony-dell records the failures and a chaba-admin warn event fires.

## Commits

None — spec already satisfied on master; zero-diff session.

lessons:
- Dispatch cards can be re-queued after auto-close: check card `column`/
  `verified` and `git merge-base --is-ancestor` for the cited merge
  commit before re-implementing — this run was a verified no-op.
- `_retryable_fetch_error` classification is unit-testable without
  network: construct `urllib.error.HTTPError`/`URLError` instances and
  assert retryable vs fail-fast per status class.
