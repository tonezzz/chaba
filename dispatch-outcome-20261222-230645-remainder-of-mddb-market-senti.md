# Dispatch outcome — market-sentiment MDDB history done-when day-1 verified + publish retry

Card: mddb-market-sentiment-doc-is-rolling-1-d-c58-spec-gap-6becd6
Parent chain: mddb-market-sentiment-doc-is-rolling-1-d-c5888d
(spec-gap remainders of 030428 publish / 032555 consumers /
034321 + 25691220 verify passes)
Branch: dispatch/20261222-230645-remainder-of-mddb-market-senti
Trail doc: docs/ssot/jobs/lab/2026-12-22-market-sentiment-donewhen-day1.yml

## What this dispatch covered

Only the remaining spec item: "Done-when: after two consecutive daily
runs, both days retrievable from MDDB without local files." Two parts:

1. **Verified day 1 live.** mddb-cms :11027 recovered since the last
   pass. `market-sentiment-2026-12-22` exists in `ada-cms-automation`
   (meta kind=sentiment-history, series=market-sentiment,
   history_date=[2026-12-22], written_by=news_sentiment.py,
   updatedAt = 2026-12-22 06:33:01 +07 — the real scheduled
   gold-thb-usd-lab run). Body carries all three assets (xau -0.0333
   n=30, thb -0.0667 n=30, set +0.2667 n=30, scorer=lexicon — the LLM
   flip merged later in the day). Rolling `market-sentiment` doc
   updated at the same timestamp — CMS contract intact. Retrieval used
   only `/v1/search` + `/v1/get` against MDDB — no local files.
   Dec 20/21 produced no docs (:11027 wedged; permanent gaps per the
   run-date key design — not fabricated).

2. **Hardened the remaining failure mode.** The done-when kept slipping
   because a :11027 wedge at the 06:30 run loses the whole day —
   `_mddb_post` made a single attempt. Now `MDDB_RETRY_DELAYS =
   (20, 60, 120)` (+jitter, same `_retryable_fetch_error` classes as
   the RSS fetch path): up to 4 attempts spanning ~5min, riding out a
   cms-wedge-watchdog auto-restart cycle (~2-4min observed today:
   restart 12:18 -> healthy 12:20). Other 4xx raise immediately;
   exhaustion re-raises so the best-effort publish contract is
   unchanged. Covers rolling-doc add, history-doc add, and the
   subset-run sentiment search.

## Changes

- `experiments/gold-thb-usd-causality/news_sentiment.py` — retry loop
  in `_mddb_post` (was single-shot).
- `tests/ada/test_market_news_sentiment.py` — +3 tests: transient
  URLError-then-success, 503 exhausts-then-raises, 404 raises with no
  sleep.
- `docs/ssot/jobs/lab/2026-12-22-market-sentiment-donewhen-day1.yml` —
  trail doc with verify commands + remaining gate.

## Verification

- `pytest tests/ada/test_market_news_sentiment.py` — **21/21 pass**
  (18 prior + 3 new retry tests).
- `py_compile` clean; module loads; live `_mddb_post('search',
  filter history_date exists)` against healthy :11027 returned the
  2026-12-22 doc — the exact retrieval the done-when requires.

## Done-when status — STILL partial (time-gated, ~7h)

Day 1 of 2 verified. Day 2 requires the **2026-12-23 06:30 +07**
gold-thb-usd-lab run on tony-dell (one run/day; a same-day rerun
rewrites the same date key — cannot produce a second day in-session;
fabricating dates is forbidden). If this branch merges and
chaba-repo-sync lands it before 06:30, the retry also protects that
run; even unmerged, a healthy :11027 writes the doc regardless.

Verify after tomorrow's run (also in trail doc):

    curl -s -X POST http://100.102.134.91:11027/v1/search \
      -H 'Content-Type: application/json' \
      -d '{"collection":"ada-cms-automation","query":"",
           "filter":{"history_date":{"exists":true}},"limit":500}'

Done when BOTH `market-sentiment-2026-12-22` and
`market-sentiment-2026-12-23` return. If 12-23 is missed, the clock
restarts at the next healthy day — each landed day is permanent.

Consumer note: sparkline needs >=3 scored days AND the market:news
block is stale since 12-15 (separate bug — corrupted registry feeds,
card `cms-auto-market-report:news` in review, fix PR #400). Eval
re-test self-gates at ~200 days. Both already delivered/unit-verified
in prior phases.

spec_coverage:
  - item: "Done-when: after two consecutive daily runs, both days retrievable from MDDB without local files"
    status: partial
    note: "day 1/2 VERIFIED live: market-sentiment-2026-12-22 in ada-cms-automation via /v1/search history_date filter, no local files, written by real 06:33 run. Day 2 gated on 2026-12-23 06:30 +07 scheduled run — cannot occur in-session; added _mddb_post bounded retry (20/60/120s) so a mid-run wedge can't lose the day. 21/21 tests. Verify cmd in trail doc docs/ssot/jobs/lab/2026-12-22-market-sentiment-donewhen-day1.yml"
  - item: "Parent spec context — publish path appends per-date scores to append-only MDDB store (phase 1)"
    status: done
    note: "2d1e76ecfb4 merged; live doc market-sentiment-2026-12-22 proves it end-to-end"
  - item: "Parent spec context — consumers: sentiment_overlay_eval re-test + market-report sparkline (phase 2)"
    status: done
    note: "33d1e1676d1 merged; live sparkline additionally gated by unrelated market:news feed bug (card cms-auto-market-report:news, PR #400) and >=3-day coverage"

lessons:
  - The done-when is now ONE scheduled run away: day-1 doc verified live 2026-12-22; next dispatch after 06:30 +07 can close it with a single /v1/search — check for market-sentiment-2026-12-23 before re-deriving state.
  - mddb-cms :11027 wedge cycle is ~4min end-to-end (probe fails -> 3 strikes -> auto-restart -> healthy ~2min later); a 20/60/120s retry in _mddb_post covers it — but keys are run-date so any wedge LONGER than the retry window still loses the day permanently.
  - merge-sweep's spec-gap auto-card failed with HTTP 400 for ~1.5h (21:29->22:59) before landing this card — if a remainder card seems missing, check card comms for 'auto-card failed' lines before assuming the gap was never carded.
  - /v1/search 'query' does substring matching over content, not key-prefix — to enumerate a doc family use filter on a dedicated meta field (history_date exists) or /v1/get per key.
