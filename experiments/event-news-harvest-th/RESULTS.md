# Thai-language news harvest for event-study catalog v2 (OPS-2719)

GDELT artlist replacement. The 2026-12-19 GDELT backfill for
OPS-2696/2697/2698 catalog v2 was killed after hours of HTTP-429
backoff (GDELT throttles to ~1 req/few-min/IP) with **0 articles**.
`harvest.py` harvests the same four event classes from **Google News
RSS** instead — same idiom as `experiments/fdi-sector-impact/
news_event_feeds.py` (per-query feeds, seen-file dedupe, paced), but
with timeline batching for history.

## Verified Google News RSS facts (probed 2026-12-20)

- `after:YYYY-MM-DD before:YYYY-MM-DD` reach back to **at least 2016**
  (2020 layoffs=44 hits/yr, 2016=5 hits/yr — recall thins pre-2018).
- `after:`/`before:` are **inclusive of both boundary dates**
  (probe: `after:06-01 before:06-08` returned 06-01..06-08).
- ~**100-item cap** per query — saturated windows are auto-bisected
  (year → halves → …, min span 14d, depth 6).
- Thai boolean queries work: `(EIA OR EHIA) (เห็นชอบ OR อนุมัติ OR
  ไม่ผ่าน)` took the EIA class from 1 hit/yr (bare `EIA EHIA`) to 24.
- `hl=th&gl=TH&ceid=TH:th` for Thai queries; `hl=en&gl=TH&ceid=TH:en`
  for the English-language Thai press leg (Bangkok Post, The Nation,
  Reuters TH).

## Query plan → catalog

| class     | catalog                  | OPS   | example query |
|-----------|--------------------------|-------|---------------|
| layoffs   | event-layoffs-th         | 2698  | `ปิดโรงงาน เลิกจ้าง`, `(ส่งเลิกจ้าง OR เลิกจ้าง) (พนักงาน OR ลูกจ้าง OR คนงาน)`, `(นัดหยุดงาน OR สไตร์ก) (สหภาพ OR พนักงาน OR โรงงาน) ไทย`, `ปิดกิจการ โรงงาน`, EN `(factory closure OR plant closure OR mass layoff) Thailand` |
| eia       | event-eia-th             | 2696  | `(EIA OR EHIA) (เห็นชอบ OR อนุมัติ OR ไม่ผ่าน OR รายงาน)`, `รายงาน EIA`, `(ศาลปกครอง OR ศาลฎีกา) (EIA OR EHIA OR สิ่งแวดล้อม)`, `(มลพิษ OR น้ำเสีย OR อากาศเสีย) โรงงาน`, `มาบตาพุด`, EN `(EIA OR EHIA OR "environmental impact") Thailand (approval OR rejected OR court)` |
| boi       | event-contracts-th       | 2697  | `BOI ส่งเสริมการลงทุน`, `(คณะกรรมการส่งเสริมการลงทุน OR บอร์ด BOI) (อนุมัติ OR เห็นชอบ OR โครงการ)`, `สิทธิประโยชน์ BOI`, EN `("Board of Investment" OR BOI) Thailand (promotion OR incentive OR approval)` |
| contracts | event-contracts-th       | 2697  | `(ได้สัญญา OR คว้าสัญญา) (โรงงาน OR โครงการ OR ก่อสร้าง OR ผลิต)`, `(เซ็นสัญญา OR ลงนามสัญญา) (…)`, `(ชนะประมูล OR ได้รับสิทธิ์ประมูล) (…)`, EN `(contract win OR wins contract OR signs contract) Thailand (…)` |

## Output — `data/news_harvest_th.jsonl` (gitignored data tier)

One record per article:

```json
{"date": "2024-11-28", "pub": "Thu, 28 Nov 2024 ...", "source": "...",
 "headline": "...", "url": "https://news.google.com/rss/articles/...",
 "tickers": ["GPSC"], "class": "layoffs", "catalog": "event-layoffs-th",
 "lang": "th", "query": "...", "window": {"start": "...", "end": "..."},
 "fetched_at": "..."}
```

Spec fields `date/source/headline/url/ticker?` are all present;
`tickers` is a list (one headline can name several names) and `class`/
`catalog`/`query`/`window` carry provenance for the catalog builders.
`url` is the Google News redirect link (same convention as the
`news_candidates.jsonl` pool) — resolve downstream if a canonical URL
is needed.

`tickers` = SET-universe symbols (`set_pit_sectors.csv`, 323 names via
`$DATA_DIR`) matched as `[(XXX)]` brackets or bare all-caps tokens
(len≥3, jargon stoplist). Sparse by design — Thai headlines mostly
name companies in Thai script; entity resolution is the catalog
builder's job.

## First run (2026-12-20, 2018-01-01 → 2026-12-20)

- **5,486 unique records**, 0 dupes (title+source dedupe)
- class: layoffs 1,310 / eia 2,015 / boi 985 / contracts 1,176
- catalog: event-layoffs-th 1,310 / event-eia-th 2,015 /
  event-contracts-th 2,161
- years: 2018:331 2019:331 2020:396 2021:414 2022:457 2023:471
  2024:658 2025:650 2026:1,778 (denser recent years = more bisected
  sub-windows recovered under the 100-cap)
- 203 fetch units done, **0 failed**, 160 live requests + 43 cache
  hits, ~9 min wall clock at 3 s pacing
- state: `data/state.json` (done/failed units), `data/seen.txt`
  (dedupe keys), `data/rss_cache/` (raw pages — reruns are free)

## Resumable / paced

- `data/state.json` records every completed (query × window) unit —
  killed runs resume where they stopped; failed units retry next run.
- `data/rss_cache/<unit>.json` caches each RSS page — bisect retries
  and whole reruns cost zero requests for cached windows.
- `--interval` (default 3 s) paces request starts; HTTP 429/5xx/timeout
  → exponential backoff (30 s→300 s cap, 6 attempts) then the unit is
  marked failed, never lost.
- `--from/--to/--classes/--lang/--max-units/--budget-min/--dry-run/
  --status` for scoped top-ups (e.g. extend `--to` monthly).

## Known limitations (read before catalog building)

- **Recall, not exhaustive**: Google News RSS returns a "top stories"
  snapshot per window, not the full firehose. Bisecting recovers most
  of the cap losses but very high-volume days can still truncate
  (marked implicitly by `n>=95` leaves in state.json).
- **Noise is expected** — this is a candidate pool. Facebook/social
  items, gossip pieces matching `ได้งาน`, and EN-query non-Thai hits
  (e.g. Linde/Hail-Ghasha) all ride along; catalog builders filter by
  entity/event-type relevance.
- **2026 density** is inflated vs older years (recent-news index bias
  + more bisected windows); normalize before cross-year comparisons.
- Thai-name → ticker resolution is NOT done here (only Latin-ticker
  hints, 213/5,486 records); downstream needs a Thai alias pass or
  LLM extraction — same gap the OSOS→ticker mapping hit on the BOI leg.

## Consumption

Catalog v2 builders for event-eia-th / event-layoffs-th /
event-contracts-th read `data/news_harvest_th.jsonl`, group by
`class`+`catalog`, cluster headlines into events (same-story dedupe
across queries already handled; cross-source clustering is theirs),
extract {date, ticker(s), event_type, value} → `catalog/events.jsonl`.

Rerun / top-up:

```bash
cd experiments/event-news-harvest-th
python3 harvest.py                      # resume/extend (state+cache)
python3 harvest.py --from 2026-01-01    # scoped re-pull
python3 harvest.py --status             # progress
```
