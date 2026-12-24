# Dispatch outcome — news-feed-registry-single-source

Card: `news-feed-registry-single-source` · branch `dispatch/20261213-164224-today-verified-2026-12-13-scri` · commit `17deb0312f1`

## What changed

Feed URLs now live in exactly one file: **`scripts/ada/news-feeds.json`** is the
canonical feed registry. The 7 finance feeds (`gn-fin-{gold,thb,set,dollar,oil}-en`,
`gn-fin-th-th`, `kaohoon-finance`) are flagged `"market": true`.

- `scripts/ada/market-news-feeds.json` — shrunk to a page→feed-name map
  (`market-report.feeds` = 7 names, no URLs). Still carries per-page
  `interval_min`/`since_hours`/`max_items`/`_require_default`.
- `scripts/ada/market-news-update.py` — new `load_feed_registry()` (env
  `NEWS_FEEDS`, default sibling `news-feeds.json`) + `resolve_feeds()` +
  `canonical_declared()`; `effective_config()` resolves names→(name,url)
  pairs. Accepts bare names, legacy `[name,url]` pairs, and `{name,url}`
  dicts — old configs, the live MDDB `market-report:news` registry doc,
  `--feed name=url`, and the `MARKET_NEWS_FEEDS` env override all keep working.
- Registry write-back stores feed **names** (not frozen URL pairs) via
  `canonical_declared()` — otherwise the MDDB doc's stored pairs would
  override the seed forever and `news-feeds.json` URL edits would never
  reach the market block. Self-heals on the first post-merge run.
- `news-fetch.py` untouched — feed schema unchanged, `market` key ignored.
- `docs/ssot/infrastructure/ssot.jobs.yml` — market-news-refresh note updated.
- Trail doc: `docs/ssot/jobs/ada/2026-12-13-news-feed-registry-single-source.yml`.

## Verified

- `news-fetch.py --dry-run` — all 25 feeds fetch+filter; fin-* items shown.
  `gn-fin-thb-en` 0-kept is correct filter behavior (all require-matching
  items >48h old; fresh items are Bybit converter spam the regex rejects).
- `market-news-update.py --dry-run --force` — resolved all 7 names→URLs,
  fetched live RSS (one transient GN 429 on gn-fin-th-th, warn+continue by
  design), rendered en+th `<!-- market:news -->` blocks against live MDDB.
- Unit-checked `resolve_feeds`/`canonical_declared`/`effective_config`:
  names resolve, legacy pairs pass through, registry-matching pairs
  collapse to names in write-back, ad-hoc pairs preserved.
- `grep` confirms no feed URL appears outside `news-feeds.json` under `scripts/`.

## Not done (noted in trail doc)

`experiments/gold-thb-usd-causality/news_sentiment.py` ASSETS queries remain a
third copy of similar Google News queries — intentionally kept: it builds URLs
from query+gl+ceid with per-asset lookback/require knobs, and lab point-in-time
autonomy justifies its own copy. Optional future work: shared query→URL
builder, not a shared feed list.

## Deploy note

Hosts pick this up via `chaba-repo-sync.timer`; `market-news-refresh` (idc03,
hourly :10) and `wp-news-fetch` (idc03, hourly) run from
`~/CascadeProjects/chaba` — no unit changes needed, no reinstall.

lessons:
- write_state() persists the merged cfg into the MDDB registry doc, and the
  doc overrides the seed every run — resolving names->URLs without
  canonicalizing the write-back would freeze URLs in the doc and silently
  defeat the single-source refactor. Store declared names, not resolved pairs.
- Google News RSS "0 kept" can be correct: gn-fin-thb-en's fresh items were
  all Bybit converter spam rejected by the require regex; matches existed but
  were all >48h old. Check pubDate vs --since-hours before suspecting a bug.
