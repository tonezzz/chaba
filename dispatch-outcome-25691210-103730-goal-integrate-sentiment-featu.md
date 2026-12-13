# Dispatch outcome — lab-gold-thb-causality-v2-features (attempt 2)

## What changed

- `experiments/gold-thb-usd-causality/score_window.py` — added the
  sentiment leg of the v2-features card. Three pre-registered variants
  scored walk-forward alongside threshold/always/cotgate:
  - `sentgate` — suppress the THB->XAU threshold call when news
    sentiment strongly opposes it (one-sided news flow = sit out).
  - `sentaug` — when |sentiment| >= SENT_FLOOR (default 0.10, env
    override) the news flow takes the call; otherwise threshold stands.
  - `sentsolo` — pure sentiment direction on strong-news days, flat
    otherwise; isolates standalone sentiment edge.
  - Sentiment source: existing `data/news_sentiment.csv` (lexicon
    scorer, daily 06:30 job). Missing/pre-coverage days degrade to the
    threshold signal; a `sentiment_coverage` block in
    `data/scored_window.json` isolates sentiment-informed days (covered
    n, variant vs threshold accuracy on same days, paired diff-day
    outcomes). `data/predictions.csv` gained `signal_sent*`, `sent_score`,
    `correct_sent*` columns.
- Regenerated tracked snapshots `data/predictions.csv` +
  `data/scored_window.json` from live tony-dell lab data
  (returns.csv through 2026-12-09, cot_gc.csv, news_sentiment.csv).
- `docs/ssot/jobs/lab/2026-12-10-gold-sentiment-features.yml` — job doc
  with metrics, caveats, verification, follow-ups.

## Result / metrics vs prior threshold

Baseline (same run): threshold OOS 57.98%, last-30 window 40.0%;
card's reference baseline 58.2% OOS. Sentiment variants: sentgate
57.96% OOS, sentaug 57.91% OOS, sentsolo 0/3 on covered calls.
sentiment_coverage: only 3 OOS prediction days carry sentiment
(2026-12-06..08; news_sentiment.csv has 5 scored days from 2026-12-05,
Dec-5 was a Saturday with no trading row). On those 3 days threshold
went 1/2, sentgate 0/1 (suppressed the one correct call), sentaug 0/3,
sentsolo 0/3 — n=3, pipeline smoke test only, NO statistical verdict.
The ~30d coverage gate (~2027-01-04) and card review_by 2027-01-15
stand; the daily gold-thb-usd-lab job picks up the variants automatically
on merge (score_window.py already in its exec chain).

## Education consolidation

`Education:Gold-Thb-Usd-Vector-Analysis` (lesson-32518e35af20) —
prepended a dated consolidation/status block (EN + TH) cross-linking to
`Education:Gold-Lab-THB-Causality-How-To-Read` and
`Education:Gold-Thb-Usd-Strategy-Ideas`; full tuning-ladder content
preserved (it remains the record of that research branch). Verified
live via /lesson op:get source=wiki.

## Verified non-result (worth keeping)

Gemini proxy `http://100.102.134.91:4000`: `GET /v1/models` returns
200 in ~0.15s but `POST /v1/chat/completions` hangs — minimal call
produced no response in 30s; `news_sentiment.py --dry-run` with
`NEWS_SENTIMENT_SCORER=llm` timed out at the 90s limit. Same degraded
state as 2026-12-05 — the scorer flip precondition is NOT met. Also
noted: flipping mid-window creates a scorer seam in news_sentiment.csv.

## How to verify

- `git show d9ca49ec042` — code + regenerated snapshots + job doc.
- On tony-dell exec checkout after merge+sync:
  `cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality &&
  .venv/bin/python score_window.py` → prints all six variants;
  `data/scored_window.json` → `.sentiment` block.
- Lesson: POST /lesson op:get source=wiki topic=gold-thb-usd-vector-analysis
  shows the consolidation block at top.

## Notes for next attempt / merge-sweep

- Attempt 1 (con01) exited ~80s CPU with 6 uncommitted files; its branch
  never reached origin so nothing was recoverable — this run redid the
  work from scratch.
- `experiments/gold-thb-usd-causality/data/` is gitignored EXCEPT nine
  tracked snapshot files; `git add` warns on the dir but stages tracked
  modifications fine.
- The three ignored inputs (returns.csv, cot_gc.csv, news_sentiment.csv)
  were copied from the live exec checkout for the verification run —
  they are regenerable and were not committed.

lessons:
- gemini proxy :4000 /v1/models 200 does NOT mean completions work — probe a real chat completion before declaring the LLM scorer path healthy.
- news_sentiment.csv coverage started 2026-12-05; only ~3 OOS prediction days existed at dispatch time — sentiment eval is a ~2027-01-04 gate, not doable in-session.
- attempt-1 dispatch branches may never push; dirty worktree files on the runner host are unrecoverable — redo rather than hunt.
- score_window.py variants degrade gracefully on missing feature files (returns None -> neutral pass-through) — copy the gitignored inputs from the live exec checkout to run it in a worktree.
