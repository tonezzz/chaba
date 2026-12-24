# Dispatch outcome — set-pit-constituents (OPS-2289), attempt 2

## What changed

Point-in-time SET50/SET100 constituent membership is assembled and
landed, commit `2bcd9c36014` on `dispatch/25691213-140540-...`.

- `experiments/gold-thb-usd-causality/live/fetch_set_index_reviews.py`
  + `live/set_index_review_files.json` — downloader + committed
  manifest of all 55 official SET semi-annual index-review documents
  (XLS 2005–2014, PDF 2015–H2-2026) hosted on `media.set.or.th`
  (not Incapsula-gated; the www HTML page is).
- `live/parse_set_index_reviews.py` — PDF (pdftotext -tsv
  visual-row clustering, two-column layouts) and XLS (xlrd;
  symbol-column autodetect, replacement/reserve-section cutoff,
  delist-note filtering for the ATC+RRC→PTTAR merger era, flag-column
  combined sheets like H1-2014, ` *`-suffixed suspended tickers,
  digit ticker "1").
- `live/build_set_constituents_pit.py` — emits
  `data/set_constituents_pit.csv` (8097 rows):
  `index,symbol,valid_from,valid_to,source_file,published`.
  Interval rules: latest pre-period doc defines the whole period;
  in-period update/revised docs split at publication date (the
  knowable boundary). Corrects the SET "Update on April 2, 2024"
  year typo for the H1-2025 revise (boundary 2025-04-02).
  Normalizes era ticker "1"→"TRUE".
- `live/set_constituents.py` — lab loader: `members_on(index,date)`,
  `intervals(index)`, `member_span(index,symbol)`, `verify` CLI.
- `data/set_index_reviews/rosters.jsonl` — parsed intermediate
  (committed for audit; raw 14MB files re-fetchable via the fetch
  script).
- `docs/kb/point-in-time-backtest.md` §3 — checked off with usage
  notes; `docs/ssot/jobs/experiments/2026-12-13-set-pit-constituents.yml`
  — job trail.

## Result

- Coverage: SET50 + SET100, 2005-01-01 → 2026-12-31, contiguous
  semi-annual periods (108 roster intervals).
- `python3 live/set_constituents.py verify` → 6/6 PASS
  (PTTAR merger, HEMRAJ→THCOM 2015-04-29 split, GLOW-out n=49
  2019-05-28, H1-2025 boundary, coverage).
- "Who was in SET50 on date t" is answerable without look-ahead:
  mid-period changes take effect at document publication, never
  earlier.

## Scope notes / honest limits

- **MAI**: it is a *composite* index over all mai-listed common stocks
  (excl. >3-month suspensions) — SET publishes no constituent review
  docs. Membership = mai listed universe (IPO/delist/migration
  calendar); no MAI per-stock prices exist in the lab. Documented in
  KB §3; a MAI stock-level backtest needs that universe + prices first.
- **Delisting**: index removal ≠ delisting. Convention documented:
  terminal mark = last traded close from the siamchart archive;
  successor-ticker mapping for mergers via review-doc notes +
  `remap_predecessor_tickers.py`.
- **Corporate actions**: siamchart CSVs are raw prices; adjustment
  approach = SET `stock_corpaction.json` events (caType XS/XR/XB/XD,
  xdate). Coverage today = 52 fetched tickers — delisted names need
  API backfill (noted in KB §3).
- **Weights**: review docs carry no weights; cap-weight approximation
  must come from prices×shares.
- One source-data artifact kept verbatim: SCIB in H1-2005 SET50 sheet
  but absent from the SET100 sheet (SET's own file).

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 live/set_constituents.py verify
python3 live/set_constituents.py members SET50 2015-05-15 | wc -l   # 50
```

lessons:
- set.or.th HTML pages are Incapsula-gated (403) but media.set.or.th document links are not — fetch review files direct; the constituents-list page snapshot on Wayback yields the full link manifest.
- SET XLS review sheets vary wildly by era: numbered vs unnumbered rosters, Thai/EN variants, flag-column combined sheets, "Replacement list"/reserve sections that must be cut off, ` *`-suffixed suspended tickers, and digit ticker "1" for TRUE — all handled in parse_set_index_reviews.py.
- PDF rosters are two-column; pdftotext -tsv needs global top-clustering per page, not sequential row merging, or same-row words split apart.
- SET review docs include mid-period "revised"/"update" files — treat publication date as the membership-change boundary and the latest pre-period doc as the period base.
- SET publishes a year typo in at least one doc (H1-2025 revise "April 2, 2024") — sanity-check published dates against the period before trusting them.
