# Dispatch outcome — remainder: parallel lexicon CSV for news_sentiment

Card: `lab-flip-live-thb-sentiment-scorer-to-ll-ced026-spec-gap` (OPS-3087, remainder of OPS-2827) · Branch: `dispatch/25691222-235343-remainder-of-lab-flip-live-thb`

## What changed

The one uncovered spec item — "keep lexicon CSV writing in parallel for
comparison" — is implemented in `experiments/gold-thb-usd-causality/news_sentiment.py`
(the prior dispatch correctly flagged it needed a script change and left
it because OPS-3066 might touch the file; OPS-3066 is still backlog and
its diff region — `score_with_llm`/model default — is disjoint):

- **Parallel lexicon series**: every non-dry run now also writes
  `data/news_sentiment_<asset>_lexicon.csv` (xau/thb/set) — same
  `date,score,n_headlines,scorer` schema, scorer always `lexicon`.
  The lexicon pass is always computed (`score_headlines()`), so on
  llm-success days both constructs accumulate on the same headline
  pools — direct same-day comparison for the ~2027-01 eval.
- **Scorer column on all sentiment CSVs**: the spec's parenthetical
  ("scorer column already distinguishes used=llm vs lexicon") was only
  true for MDDB/stdout — the CSV had no scorer column. Now
  `date,score,n_headlines,scorer`; new rows tagged `llm`|`lexicon`,
  pre-column rows read back with `scorer=""` (all lexicon-era). All
  consumers read by key (pandas/`csv.DictReader`) — verified
  score_window, tech_snapshot, sentiment_eval, macro_ctx, jump_hazard.
- **JSONL per-headline dual scores**: `news_headlines_YYYY-MM.jsonl`
  records gain `scorer` + `lexicon_score` — the file's stated purpose
  (lexicon audits, scorer-seam forensics) now has the data.
- **Self-seed isolation**: `write_lex_csv()` never reads the main CSV —
  post-flip main rows may be llm and would fabricate lexicon history.
  The lexicon series starts at first run of this code (~2026-12-23,
  same day as the first scheduled llm run); pre-flip lexicon rows stay
  in the main CSVs (scorer empty/lexicon).
- **Unchanged**: MDDB `market-sentiment` publish shape `{score,n,scorer}`
  (existing tests assert exact dicts), lexicon fallback contract,
  xau legacy mirror mirrors main series only.

Also added `tests/test_news_sentiment_dual_write.py` (9 tests) and trail
doc `docs/ssot/jobs/lab/2026-12-23-news-sentiment-lexicon-parallel.yml`.

## Verification

- `pytest tests/test_news_sentiment_dual_write.py` — 9/9 pass.
- Regression `pytest tests/ada/test_market_news_sentiment.py
  tests/ada/test_news_feed_health.py` — 31/31 pass.
- Live smoke `news_sentiment.py --dry-run xau` — real RSS fetch, 30
  headlines, `score=-0.433 n=30 scorer=lexicon lexicon=-0.433`,
  per-headline `used/lex` pairs print correctly; nothing written.
- Deploy path: no unit change needed — gold-thb-usd-lab runs the script
  from the tony-dell exec checkout (`~/CascadeProjects/chaba`), synced by
  chaba-repo-sync (~15min cadence) after merge. First proof: 2026-12-23
  06:30 +07 run should log `scorer=llm lexicon=<score>` per asset and
  create the three `_lexicon.csv` files under
  `experiments/gold-thb-usd-causality/data/` on tony-dell.

spec_coverage:
  - item: "Keep lexicon CSV writing in parallel for comparison (scorer column already distinguishes used=llm vs lexicon in output)"
    status: done
    note: "news_sentiment.py now dual-writes: main CSV keeps the used scorer (llm post-flip) AND news_sentiment_<asset>_lexicon.csv accumulates the lexicon construct daily on the same pools; CSV scorer column added so used=llm vs lexicon is self-describing in output (was MDDB/stdout-only before); JSONL carries per-headline scorer + lexicon_score. 9 new unit tests + 31 regression tests pass; dry-run smoke verified."

lessons:
  - The spec's "scorer column already distinguishes" claim was aspirational — the CSV had no scorer column (only MDDB docs + stdout did); verifying output-schema claims against the actual writer beats trusting the parenthetical.
  - A parallel comparison series must self-seed, never seed from the mixed-construct main CSV — post-flip main rows would fabricate lexicon history; the pre-flip lexicon history remains reachable via the main CSV's empty/lexicon scorer rows.
  - Adding a CSV column is safe here only because every consumer reads by key (pandas/DictReader) — check readers before assuming schema freeze; _hist.csv GDELT files are a different construct, don't confuse them.
  - lexicon_scores is ~free (substring matching, <=30 headlines) — always computing it for the parallel series costs no gateway spend; keep it that way (no LLM call for the comparison leg).
