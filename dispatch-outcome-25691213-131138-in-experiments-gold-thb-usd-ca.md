# Dispatch outcome — news-sentiment-jsonl-pub-ts (OPS-2292)

Card: `news-sentiment-jsonl-pub-ts` — persist article pub timestamps in
`news_headlines_*.jsonl` + fix sort granularity in
`experiments/gold-thb-usd-causality/news_sentiment.py`.

## What changed

Commit `970234c0a43` on `dispatch/25691213-131138-in-experiments-gold-thb-usd-ca`
(1 file, +16/-10):

1. **`fetch_headlines`** — the parsed publish `datetime` is now carried
   through the pipeline instead of being truncated to
   `dt.strftime('%Y-%m-%d')`. Dedupe ("keep newest") sorts on the real
   datetime descending, so within-day ordering is publish-time order,
   not arbitrary RSS order. Naive datetimes from
   `email.utils.parsedate_to_datetime` are normalized to UTC (also fixes
   a latent `TypeError` on `dt < cutoff` for tz-less pubDates).
   Returned headline dicts now carry `pub` = ISO-8601 UTC
   (`dt.astimezone(timezone.utc).isoformat()`, e.g.
   `2026-12-13T03:27:00+00:00`) instead of the old `date` day-string
   (which was only used internally for sorting anyway — nothing else
   consumed it).

2. **`append_jsonl`** — each record gains `"pub": h.get("pub")`
   alongside the unchanged `{date, asset, title, source, score}`.
   `date` remains the scoring date; the dedup key
   `(date, asset, norm_title)` is untouched. Schema is additive — the
   only reader is the dedup scan in the same function.

3. Module docstring updated to document the new field.

## OPS-2291 coordination

No OPS-2291 card or dispatch branch exists yet (`git branch -r` shows no
Thai-coverage work on this file; board-api has no OPS-2291 card). This
change touches only `fetch_headlines`/`append_jsonl`; when Thai coverage
lands it inherits `pub` automatically since it flows through the same
headline dicts. Whichever merges second rebases trivially — the diff is
16 lines in two functions.

## Verification (all on tony-dell, live)

- `python3 news_sentiment.py --dry-run` — all 3 assets fetch and score;
  output unchanged in shape.
- Ordering check: imported module, asserted `pub` parses tz-aware and
  headlines are strictly `pub`-sorted desc for xau (17), thb (6), set (2).
- **Live run**: ran a copy of the script in a scratch dir inside the
  worktree (real Google News fetch, real lexicon scoring, real writes —
  kept out of the exec checkout's `data/`). Produced
  `news_headlines_2026-12.jsonl` where every record carries
  `{asset,date,pub,score,source,title}`; `pub` values confirmed
  ISO-8601 UTC and newest-first.
- **Dedup re-run**: second live run appended 0 records (25 → 25 lines).

## Schema note

`news_headlines_YYYY-MM.jsonl` record schema is now:
`{date, asset, title, source, score, pub}` — `pub` is the article
publish timestamp (ISO-8601 UTC), `date` stays the scoring day. Existing
rows without `pub` remain valid; consumers should treat `pub` as
optional for back-compat with pre-2026-12-13 records.

## How to verify post-merge

- `python3 experiments/gold-thb-usd-causality/news_sentiment.py --dry-run`
- After the next scheduled run on tony-dell:
  `tail ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/news_headlines_$(date +%Y-%m).jsonl`
  — new rows carry `pub`; `python3 -c "import json,sys; [json.loads(l) for l in open(f)]"` parses clean.

## Lessons

- `email.utils.parsedate_to_datetime` can return naive datetimes; always
  `replace(tzinfo=utc)` before comparing to an aware cutoff — the old
  code would have crashed on a tz-less pubDate.
- Dispatch worktrees have a partial gitignored `data/` (predictions etc.
  but no news CSVs) — for live-run verification of `news_sentiment.py`,
  copy the script into a scratch dir inside the worktree so `ROOT/data`
  stays contained; do not write into the exec checkout's real `data/`
  from unmerged code.
