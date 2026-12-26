# Dispatch outcome — Thai-language news harvest for event-study catalog v2 (OPS-2719)

## What changed

New experiment `experiments/event-news-harvest-th/` (commit `bae9ecc4d0d`):

- `harvest.py` — Google News RSS harvest replacing the dead GDELT leg.
  19 queries across 4 event classes × TH+EN language legs, yearly
  windows with auto-bisect under the ~100-item RSS cap, 3 s pacing,
  exponential backoff on 429/5xx, resumable via `data/state.json` +
  `data/seen.txt` + `data/rss_cache/`.
- `RESULTS.md` — verified RSS facts, query plan, first-run stats,
  limitations, consumption contract.
- `.gitignore` — `data/` + `*.log` (pool stays out of git, same
  convention as `fdi-sector-impact/data`).

## Result

**Working harvest path delivered and exercised end-to-end.** First
full run 2018-01-01 → 2026-12-20 produced **5,486 unique records** in
`experiments/event-news-harvest-th/data/news_harvest_th.jsonl`
(gitignored — lives in this worktree on tony-dell; promote to a
canonical host/tier path if catalog builders run elsewhere):

- layoffs 1,310 → `event-layoffs-th` (OPS-2698)
- eia 2,015 → `event-eia-th` (OPS-2696)
- boi 985 + contracts 1,176 = 2,161 → `event-contracts-th` (OPS-2697)
- 203 fetch units done, **0 failed**, ~9 min at 3 s pacing
- record schema: `{date, source, headline, url, tickers[], class,
  catalog, lang, query, window, fetched_at}` — spec's
  `{date, source, headline, url, ticker?}` plus provenance

Option chosen: **(b) Google News RSS** — verified empirically to reach
≥2016 via `after:`/`before:` (both bounds inclusive, probed), with
Thai boolean queries fixing the recall gaps that sank bare GDELT
terms. (a) GDELT remains dead (~1 req/few-min/IP throttle); (c)
settrade/kaohoon unnecessary — RSS covers all four classes including
non-SET-disclosure news (layoffs, BOI, EIA rulings).

## How to verify

```bash
cd experiments/event-news-harvest-th
python3 harvest.py --status     # done/failed units + record count
head -3 data/news_harvest_th.jsonl   # record schema
python3 harvest.py --dry-run --max-units 2   # live smoke test
```

Spot-check: `python3 -c "import json;[print(json.loads(l)['headline'][:80]) for l in list(open('data/news_harvest_th.jsonl'))[500:505]]"`

## Caveats for catalog v2 builders

- Pool is recall-oriented: Facebook/social items, gossip false-positives
  (`ได้งาน`), and non-Thai EN-query hits ride along — downstream filters.
- 2026 is ~40% of records (recent-index density + more bisected windows).
- `tickers` hints are sparse (213/5,486) — Thai-name→ticker resolution
  is downstream work, same gap as the OSOS BOI leg.
- Catalog event extraction ({date,ticker,event_type,value} →
  `catalog/events.jsonl`) is the event-study cards' job, not this one.

spec_coverage:
  - item: "Working harvest path replacing GDELT for Thai corporate news (options a/b/c — pick viable one)"
    status: done
    note: "chose (b) Google News RSS; verified ≥2016 reach, Thai boolean queries, 5,486-record first run; (a) documented dead-end, (c) unnecessary"
  - item: "Thai factory closures/layoffs queries (ปิดโรงงาน เลิกจ้าง)"
    status: done
    note: "5 layoffs queries TH+EN → 1,310 records tagged catalog=event-layoffs-th"
  - item: "EIA/environmental rulings queries (EIA EHIA ไม่ผ่าน)"
    status: done
    note: "6 eia queries incl. court-rulings + pollution + มาบตาพุด → 2,015 records tagged catalog=event-eia-th"
  - item: "BOI promotions queries"
    status: done
    note: "4 boi queries TH+EN → 985 records tagged catalog=event-contracts-th class=boi"
  - item: "Contract wins queries (ได้สัญญา)"
    status: done
    note: "4 contracts queries TH+EN → 1,176 records tagged catalog=event-contracts-th class=contracts"
  - item: "Output JSONL {date, source, headline, url, ticker?} resumable, paced"
    status: done
    note: "data/news_harvest_th.jsonl 5,486 recs; state.json+seen.txt+rss_cache resumable; 3s pacing + 429 backoff; schema is spec superset"
  - item: "Feeds event-eia-th/event-layoffs-th/event-contracts-th catalog v2"
    status: done
    note: "every record carries class+catalog; pool is the feedstock — event extraction is downstream catalog-builder work on the OPS-2696/2697/2698 cards"

lessons:
  - Google News RSS after:/before: are INCLUSIVE of both boundary dates and reach ≥2016 — yearly windows + bisect-under-100-cap is a viable GDELT replacement for Thai news.
  - Bare jargon queries fail on Thai news ("EIA EHIA" = 1 hit/yr); Thai boolean groups like (EIA OR EHIA)(เห็นชอบ OR อนุมัติ OR ไม่ผ่าน) restore recall (24 hits/yr).
  - `nohup cmd > log 2>&1 &` inside a compound `&&` chain backgrounds the WHOLE chain — I accidentally ran 3 concurrent harvests; kill by pgrep -f 'python3 harvest.py', not the wrapper pid.
  - Concurrent writers to the same append-only JSONL + state.json produce dupes and lost done-marks — dedupe pass (recompute seen keys) + wipe state.json + replay-from-cache recovered cleanly.
