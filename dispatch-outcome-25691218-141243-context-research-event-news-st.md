# Dispatch outcome — lab-gdelt-news-backfill

## What changed

- `experiments/fdi-sector-impact/research/gdelt_event_backfill.py` (new):
  GDELT DOC 2.0 artlist backfill — `--make-plan` (251 fetch units over
  all study events, catalog-first rank ordering), `--fetch` (standalone,
  shardable `i/N`, 429 backoff, resumable raw cache, bisect-on-250-cap),
  `--merge` (URL+cid+normtitle dedupe into `news_candidates.jsonl`),
  `--status`.
- `experiments/fdi-sector-impact/research/gdelt_harvest_raw.py` (new):
  normalizes raw cache files into candidates for units cut off
  mid-bisect (assigns each file to the containing plan unit).
- `scripts/collect-gdelt-shards.sh` (new): pulls `raw/*.json` +
  `cand.jsonl` from the 5 remote shard hosts, harvests, merges.
- `docs/reports/2026-12-18-gdelt-backfill-event-news.md` (new): full
  report — method, GDELT constraints, results, tautology analysis.
- `docs/ssot/idea-register.yml`: news-sentiment finding added.
- `experiments/fdi-sector-impact/data/news_candidates.jsonl`: +9,246
  GDELT candidates merged (7,441 → 16,688; gitignored, live data).
- `data/gdelt_plan.jsonl`, `data/gdelt_raw/` (72 files),
  `data/gdelt_harvested.jsonl`, refreshed `event_news_*` outputs.

## Result

- Study re-run (`--placebo 25 --boot 1000 --rescore`): candidates
  7,440→16,687, links 773→1,984, matched events 21→60, **scored 16→46**.
- **Verdict: NULL** — hypotheses do not survive real n. An intermediate
  n=29 run showed marginal weak-positive; it dissolved at n=46.
- Done-when: scored >>16 ✅ (46); ≥50 events with pre-window coverage ✅
  (60 matched); honest verdict stated ✅.
- GDELT coverage partial: 25/251 units (~10%) due to extreme throttle
  (~1 req/few-min/IP fleet-wide for hours). All 40 rank-0 catalog units
  were prioritized; ~15 catalog events have dense ±16d coverage.

## How to verify

```
cd experiments/fdi-sector-impact
python3 research/event_news_study.py --placebo 25 --boot 1000
# -> "scored events (>=1 match & CAR): 46", verdict null
cat data/event_news_study.json | python3 -m json.tool | head
bash scripts/collect-gdelt-shards.sh   # resume/extend fetch results
```

Resume fetching: re-ship `research/gdelt_event_backfill.py` +
`data/gdelt_plan.jsonl` to hosts, run `--fetch --shard i/6` — raw cache
makes completed windows free. Remote caches still live at
`/tmp/gdelt_run/raw/` on idc03/mn01/con01/idc02/tony-omen.

## lessons:

- GDELT DOC query grammar: `(x)` single-term parens are rejected and two AND'd OR-blocks `(a OR b) (c OR d)` — the error msg "Parentheses may only be used around OR'd statements" only fires on the former; verify with one live probe before rebuilding a whole plan around a guessed rule.
- GDELT throttle is ~1 req/few-min/IP sustained for hours (not the documented 1/5s) — shard across host IPs and cache every response; expect ~10% plan coverage per 90min wave.
- `pkill -f`/`pgrep -f` self-matches the launching `bash -c` wrapper when the pattern appears literally in the same command — use a bracketed pattern (`name[.]py`) or split kill and launch into separate ssh calls.
- Event-targeted candidate backfills make `d_placebo.pre_n`-style real-vs-placebo chatter comparisons tautological (candidates only exist inside queried event windows) — only CAR-side placebo legs stay honest; say so in the report.
- artlist bisect drops the parent's own 250 articles on split — with `sort=dateAsc` a saturated parent and its pre-half child return identical sets, so nothing is lost; without it, parent articles silently vanish from candidates.
