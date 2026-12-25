# Dispatch outcome — vi-paper-fetch-sectors-reads-dead-yahoo-0f4312

## What changed

`scripts/vi-paper.py` `fetch_sectors()` (commit 47dc9a0 on
`dispatch/25691226-004903-scripts-vi-paper-py-fetch-sect`):

- `modules=quoteType` → `modules=assetProfile`; parses
  `result[0].assetProfile.{sector,industry}` instead of `quoteType`.
- Host order flipped to `("query1", "query2")` — query2 401s on
  assetProfile (per card verification); fallback loop kept so query2
  still covers a query1 failure.
- All-null cache self-invalidation: if the cached `sectors.json` map is
  non-empty but every value is `None` (the quoteType-era dead cache),
  it is treated as stale and refetched — no manual deletion needed.

## Verification (live, this session)

- Ran `fetch_sectors()` against all 79 symbols from the live
  `~/CascadeProjects/chaba/data/vi-paper/sectors.json` with `DATA_DIR`
  patched to a temp dir seeded with the stale all-null cache:
  - stale cache detected → full refetch → **78/79 non-null**
    (AAV.BK→Industrials, ADVANC.BK→Communication Services,
    AEONTS.BK→Financial Services, PTT-style Energy names present, etc.)
  - Cache rewritten with fresh `fetched_at` and non-null map.
  - Only `DIF.BK` is null — likely delisted/renamed; it keeps the
    `?DIF.BK` unique bucket, which is the intended missing-data path.
- Sector distribution of the 78: Financial Services 17, Industrials 11,
  Consumer Cyclical 9, Utilities 9, Consumer Defensive 9, Energy 6,
  Real Estate 5, Basic Materials 4, Communication Services 3,
  Technology 3, Healthcare 2 — real concentration exists, so cap2 can bind.
- `shadow_select()` exercised directly with fabricated gated rows
  (4× Financial Services + Energy + Industrials + unknown):
  `gate+sector-cap2` kept FS1,FS2,EN1,IN1,XX1 and dropped FS3,FS4 —
  cap binds on real sector values; unknown sector still gets a unique
  `?sym` bucket and is never blocked.
- `python3 -m py_compile scripts/vi-paper.py` clean.

## Spec coverage

spec_coverage:
  - item: "fetch_sectors() requests modules=assetProfile instead of quoteType"
    status: done
    note: "scripts/vi-paper.py:1236 — modules=assetProfile, parses result[0].assetProfile"
  - item: "keep the host fallback loop (query2 401s on assetProfile, query1 works)"
    status: done
    note: "loop kept, order now query1->query2 to skip the guaranteed-401 first"
  - item: "delete/invalidate the all-null sectors.json cache so it refetches"
    status: done
    note: "all-null map treated as stale in fetch_sectors(); live cache file untouched (gitignored data), self-heals on next refresh"
  - item: "confirm a refresh writes non-null sectors for listed names"
    status: done
    note: "live fetch over all 79 listed syms wrote 78/79 non-null sectors to a seeded cache"
  - item: "sector_cap variants measurably cap picks on the next refresh"
    status: partial
    note: "cap logic verified binding with real sectors (shadow_select test dropped 2 over-cap names); the literal next-refresh measurement happens on tony-dell after this merges and repo-sync pulls it — exec checkout still runs pre-fix code until then"

## Caveats / follow-ups

- The fix only takes effect on tony-dell after merge + `chaba-repo-sync`
  (hourly). The next scheduled vi-paper refresh will then see the
  all-null cache, refetch ~79 names (~1-2 min of polite Yahoo pacing),
  and write non-null sectors; scorer-v1-cap2 / scorer-v2-cap2 picks may
  change from that refresh on (previous picks were effectively uncapped).
- `DIF.BK` returns no assetProfile sector — probably defunct; harmless.
- Downstream sector-exclusion work (vi-th-book-sector-autopsy
  follow-up) can now rely on `data/vi-paper/sectors.json`.

lessons:
  - "Yahoo quoteSummary module keys differ per module: assetProfile lives at result[0].assetProfile (not under quoteType); query2 401s on assetProfile while query1 serves it — host order matters for cost, not just fallback."
  - "Cache-invalidation by content beats TTL for API-schema rot: an all-null map is a dead cache even when fetched_at is fresh — check value sanity, not just age."
