# Dispatch outcome — news-sentiment-py-rss-429s-silently-drop-dab237

Card: `news-sentiment-py-rss-429s-silently-drop-dab237` (OPS-2677)
Branch: `dispatch/25691219-143933-in-experiments-gold-thb-usd-ca`
Commit: `fde7f44a718` — 2 files, +201/-4. No push (per dispatch rails).

## What changed

`experiments/gold-thb-usd-causality/news_sentiment.py` only — CSV schema
and scorer untouched, per spec.

1. **Retry** — new `fetch_headlines_retry(cfg, asset)` wraps
   `fetch_headlines` per asset: initial try + 3 retries with base
   backoff 5s/20s/60s and ±25% jitter (`FETCH_RETRY_DELAYS`). Retries
   only throttle/transient failures: HTTP 429 + 500/502/503/504 and
   URLError/TimeoutError/ConnectionError/RemoteDisconnected/
   IncompleteRead. Other 4xx and XML parse errors fail fast. (Card said
   "3 attempts"; implemented as initial + 3 retries so all three
   backoff values are used — worst case 4 tries/asset, ~85s sleeps.)
2. **Stagger** — `main()` sleeps `random.uniform(2,5)`s between asset
   fetches; `fetch_headlines` sleeps 1s (`FEED_GAP_S`) between an
   asset's two feeds, so the six daily RSS hits no longer land
   simultaneously.
3. **Visible alert** — on persistent failure `emit_fetch_alert()` posts
   ONE consolidated chaba-admin Events payload per run
   (severity=warn, requires_response=true, category
   `lab-news-sentiment`) via `scripts/ada/chaba_event.py` loaded by
   path — the same lane podman-lock-watchdog / memory-health-check /
   spend-ledger use (ssh→chaba-event-log.py, HA REST fallback).
   Best-effort: never raises, job still exits 0.
4. **Sentinel** — every non-dry run rewrites
   `data/news_sentiment_fetch_status.json` (`{date, failures:{...}}`,
   gitignored job-host file) so fetch health is inspectable and
   watchdogs have a file surface.

Trail doc: `docs/ssot/jobs/lab/2026-12-19-news-sentiment-rss-429-resilience.yml`
(decision record + lane rationale + verification).

## Verification

- Ad-hoc harness (9/9 pass): retry recovers after 2×429; persistent 429
  → 4 tries + 3 backoff sleeps then raises; 404 fails fast; URLError/
  503 retried; parse error fails fast; alert payload shape + never-raise;
  `main()` staggers once between assets; one consolidated alert for
  multi-asset failure.
- Live smoke on this host:
  `CHABA_EVENT_TRANSPORT=none python3 news_sentiment.py xau --dry-run`
  → n=30, score=+0.300, en+th merged pool intact — happy path unchanged.
- `emit_fetch_alert` module-load + `send()` verified with transports
  disabled (clean False); the real transport is the same
  `chaba_event.send` the ops watchdogs use daily. Did NOT fire a fake
  event into the production Events feed.
- Done-when mapping: simulated persistent 429 → produces a visible
  alert (chaba-admin warn event + sentinel file + stderr); transient
  429 → recovers via retry. Real-world proof lands on the next
  throttled day post-merge.

## Notes for reviewer

- Deploy note: the change only takes effect on tony-dell after the
  dispatch branch merges and `~/CascadeProjects/chaba` repo-syncs
  (hourly / 15-min on dell) — no unit changes needed, same
  `gold-thb-usd-lab` 06:30 chain picks it up.
- `emit_fetch_alert` also fires on `--dry-run` fetch failures (the
  failure is real regardless of write mode) — deliberate.
- Worst-case added latency if all 3 assets fail: ~5min of backoff —
  trivial vs the 1h unit timeout.

lessons:
- Card specs saying "N attempts, backoff a/b/c" are ambiguous when len(delays) != attempts-1 — implement initial + len(delays) retries so every backoff value is used, and say so in comms.
- The chaba-admin Events feed (scripts/ada/chaba_event.py -> chaba-event-log.py, HA REST fallback) is the right "WARN that reaches monitoring" lane for exit-0 jobs; ada-ha-events MDDB collection is Ada-scoped, job-runs envelope only carries rc.
- experiments/gold-thb-usd-causality/data/ in a dispatch worktree holds only TRACKED snapshot CSVs — gitignored live CSVs (news_sentiment_*.csv) are absent; the status sentinel writes there safely since data/ ignores new files.
