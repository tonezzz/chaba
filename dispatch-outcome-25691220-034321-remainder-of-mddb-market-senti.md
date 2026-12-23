# Dispatch outcome — market-sentiment MDDB history done-when verification

Card: mddb-market-sentiment-doc-is-rolling-1-d-c5888d-spec-gap-spe
Parent chain: mddb-market-sentiment-doc-is-rolling-1-d-c5888d
Prior phases: dispatch-outcome-20261220-030428-extend-the-publish-path-news-s.md
(publish path, 2d1e76ecfb4), dispatch-outcome-20261220-032555-remainder-of-mddb-market-senti.md
(consumers, 33d1e1676d1) — both merged.
Branch: dispatch/25691220-034321-remainder-of-mddb-market-senti
Trail doc: docs/ssot/jobs/lab/2026-12-20-market-sentiment-donewhen-verify.yml

## What this dispatch covered

Only the remaining spec item: "Done-when: after two consecutive daily
runs, both days retrievable from MDDB without local files." No code
changes were needed — this was a verification/blocker-assessment pass.

## Verified state

- **Deploy**: tony-dell exec checkout `~/CascadeProjects/chaba` carries
  both commits; `news_sentiment.py` byte-identical to this worktree.
- **Schedule**: `gold-thb-usd-lab.timer` fires daily 06:33 +07 (next
  2026-12-20) — first scheduled run with `publish_sentiment_history()`.
- **Live smoke**: ran `python3 news_sentiment.py` manually ~03:57 +07
  in the exec checkout. All 3 assets scored (xau +0.100 n=30,
  thb -0.167 n=30, set -0.033 n=30, lexicon); local
  `news_sentiment_{xau,thb,set}.csv` + `news_headlines_2026-12.jsonl`
  written for 2026-12-20; publish failed **non-fatally**
  (`[mddb] sentiment publish failed (non-fatal): timed out`) exactly
  per the best-effort contract — deployed wiring proven up to the MDDB
  boundary. The 06:33 run rewrites the same date key; nothing lost.
- **Unit tests**: `pytest tests/ada/test_market_news_sentiment.py`
  — 18/18 pass on this branch.

## Blocker (unchanged from prior dispatches, now quantified)

mddb-cms :11027 (idc03) has been wedged since ~01:43 +07. The
cms-wedge-watchdog exhausted its 6/day auto-restart budget at 02:11;
probes still failing at 02:57 (32 consecutive, embed queue depth
135/4000 growing — upstream ollama 504s, same class as the 2026-12-14
incident). Card `mddb-cms-wedge-alert` states manual intervention
needed (restart budget exhausted). Until it recovers, every publish
attempt times out and no `market-sentiment-YYYY-MM-DD` docs can land.

## Done-when status

The literal criterion needs two consecutive daily runs **with a
healthy :11027** — earliest possible is docs for 2026-12-20 +
2026-12-21 verified on 2026-12-21, and it slips one day for every day
the wedge eats. It cannot be satisfied inside this session (~27h of
scheduled runs required). Exact verify commands are in the trail doc;
highlights: `/health` must be 200, then `/v1/search` with
`filter {"history_date":{"exists":true}}` on ada-cms-automation must
return two consecutive `market-sentiment-YYYY-MM-DD` keys.

Caveat recorded in trail doc: a wedged day is a permanent gap (keys
are run-date; no backfill). Do not fabricate dated docs.

spec_coverage:
  - item: "Done-when: after two consecutive daily runs, both days retrievable from MDDB without local files"
    status: partial
    note: "time+infra gated, not code gated: deploy verified byte-identical, timer fires 06:33 daily, live publish path smoke-tested (non-fatal timeout on wedged :11027), 18/18 tests. Literal 2-day MDDB retrieval impossible this session — mddb-cms wedged (watchdog budget exhausted, manual restart needed on idc03) and two daily runs need ~27h. Verify checklist in docs/ssot/jobs/lab/2026-12-20-market-sentiment-donewhen-verify.yml"
  - item: "Parent spec context — publish path appends per-date scores to append-only MDDB store (phase 1)"
    status: done
    note: "2d1e76ecfb4 merged; publish_sentiment_history() live in exec checkout"
  - item: "Parent spec context — consumers: sentiment_overlay_eval re-test + market-report sparkline (phase 2)"
    status: done
    note: "33d1e1676d1 merged; --sentiment-source mddb + market:news sparkline, 18/18 tests"

lessons:
  - mddb-cms :11027 wedge is now chronic, not transient: watchdog hit its 6/day restart cap at 02:11 and the service re-wedges within ~15min each time (embed queue grows while ollama 504s) — check card mddb-cms-wedge-alert comms before planning ANY ada-cms-automation verification; manual idc03 intervention is the only exit.
  - 'Two-consecutive-daily-run done-whens are session-proof by construction: key the outcome doc with the exact verify commands + earliest-possible date so the next dispatch (or Tony) can close it in one curl instead of re-deriving the state.'
  - Running news_sentiment.py standalone is a safe live smoke of the publish path — same-day rerun rewrites the same date key (CSV rows[today] overwrite, jsonl dedupes on date+asset+title), and a wedged MDDB produces only a stderr warning.
