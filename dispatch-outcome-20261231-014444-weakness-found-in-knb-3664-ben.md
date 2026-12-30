# Dispatch outcome — weaviate-search-recency-dedup-recurring-titles (OPS-3762)

Date: 2026-12-31 · host: tony-omen · branch: dispatch/20261231-014444-weakness-found-in-knb-3664-ben · commit: 722bbde9d4e

## What changed

Recurring-title dedupe for Weaviate search, implemented once in a shared
module and consumed by both retrieval paths (the spec's "fix belongs in
the consumer wrapper so all callers benefit" — the bench bypasses the
MCP wrapper and hits Weaviate GraphQL directly, so the same post-
processing is applied there too; that is consumer-equivalent
dedupe, not the rejected query-time boost):

- `scripts/weaviate/hit_dedupe.py` (new) — `normalize_title()` strips
  leading date/datetime prefixes (`YYYY-MM-DD[-HHMMSS]-`,
  `YYYYMMDD[-HHMMSS]-`, `dispatch-outcome-` literal), trailing `-<6hex>`
  dedup hashes, and trailing `-YYYYMMDD` dates; Buddhist-era `25xx`
  compact years normalize to CE. `hit_date_key()` prefers `lastModified`
  ISO, falls back to the latest date parsed from `path`.
  `dedupe_hits()` groups by **(normalized title, parent dir)** — the
  dir scope is deliberate: distinct same-name files (`server.py`,
  `README.md`) in different dirs must never merge — keeps the newest
  member per group at the group's best rank slot, tags survivors with
  `dedup_collapsed`.
- `mcp-servers/mcp-weaviate/server.py` — `search_kb` post-processes
  `/search` hits through `dedupe_hits`, over-fetches ×3 (cap 50) so
  collapse refills the page with distinct docs, truncates to `limit`,
  returns `dedup{collapsed,fetched,surviving}`; new optional `sort=recent`
  param orders survivors by `hit_date_key` desc; identity fallback if
  the repo module is absent. (`mcp/mcp-weaviate/server.py` is a
  documented stale mirror — untouched.)
- `scripts/weaviate/api.mjs` — `/search` GraphQL now selects and
  returns `lastModified` per hit (was dropped; until
  weaviate-search.service restarts, consumers fall back to path-date).
- `scripts/bench-retrieval-mddb-weaviate.py` — weaviate arm selects
  `lastModified` and routes raw hits through the same `dedupe_hits`
  before docref ranking; records `dedup_collapsed` per row.
- `docs/ssot/jobs/infrastructure/2026-12-31-weaviate-search-recency-dedup.yml`
  — runbook/trail doc with verification evidence and deploy notes.

## Verification

- Unit-level: all observed producer patterns collapse correctly
  (inbox `YYYY-MM-DD-HHMMSS-` + `-hex6`, dispatch-outcome CE `20261222`
  and BE `25691222` compact dates, spec-gap `-hex6` suffixes, jobs
  `YYYY-MM-DD-` prefixes); different-host dead-edge variants
  (`on-idc02` vs `on-idc03`) and infix-dated handoff-specs stay separate.
- Live wrapper probe (worktree `server.py` against live
  `tony-omen:3002`, pre-api.mjs-restart so path-date fallback active):
  `search_kb("retry-storm", limit=10)` fetched 30 → collapsed 22 → 8
  distinct docs; the retry-storm-hot-container family is a single hit
  `2026-12-29-233941-retry-storm-hot-container-detected.yml`
  (`dedup_collapsed=20`) — a 2026-12-29 item, satisfying the done-when's
  "collapsed single hit" branch.
- Official bench v2 run (`--fixture fixtures/bench-retrieval-weaviate-
  corpus-v2.json --no-publish`, inventory rebuilt this session):
  weaviate recall@5 **0.833 → 0.875** (20→21/24), MRR 0.617→0.628,
  p50 283ms. Subsets: dispatch 0.75→1.00, kanban 0.875, inbox 0.50,
  jobs/reports 1.00. d02 flips miss→hit (rank 7→4 — it IS the newest of
  its 4 siblings in the pool); i04 MRR improves; **zero regressions**.
- Pre-existing unrelated test failure noted: `tests/test_mcp_inventory.py::
  test_antigravity_registry_rows_match_tier1_surface` fails identically
  on clean tree (mcp.kanban registry drift — not this change).

## Honest residual — 3 of 4 named misses are NOT fixable by this fix

- **i01/i02 (inbox)**: qrel docs verified present in Weaviate but rank
  below the hybrid top-30 (~1000 near-identical siblings dilute the
  pool). Even in-pool, keep-newest picks a *newer* sibling, never the
  middle-aged qrel. This is a candidate-pool/recall-depth issue plus
  qrel-staleness, not a ranking issue.
- **k05 (kanban)**: qrel is the *older* spec-gap sibling (archive/,
  lm 12-26); the live cards/ sibling (lm 12-29) wins keep-newest, and
  dir-scoping keeps both anyway.
- Root cause: bench v2 known-item qrels pin specific sibling paths of
  recurring events; the correct consumer answer drifts to "newest
  sibling" as producers keep emitting — the bench now partially measures
  qrel-staleness. Filed follow-up **BEN-3793** (queued): group-aware
  qrels — any same-normalized-title+dir path counts relevant —
  recommended option (a).

## Deploy note

Code-only; takes effect as checkouts sync — mcp-weaviate wrapper on next
MCP server start, bench immediately, `lastModified` passthrough on
weaviate-search.service restart (path-date fallback covers interim;
kanban-card families without path dates get true lastModified only after
the api.mjs restart).

## spec_coverage

spec_coverage:
  - item: "post-process hits in search_kb MCP wrapper: group by normalized title (strip leading date prefix), keep newest by lastModified/path-date, report collapsed count"
    status: done
    note: "hit_dedupe.py + server.py search_kb; live probe: retry-storm 30->8 hits, family collapsed to one 2026-12-29 item (dedup_collapsed=20)"
  - item: "Optional: expose sort=recent param using lastModified property"
    status: done
    note: "sort param added; lastModified now returned by api.mjs /search (path-date fallback until service restart)"
  - item: "DONE WHEN: search_kb for retry-storm returns the 2026-12-29 item first (or collapsed single hit)"
    status: done
    note: "collapsed single hit = 2026-12-29-233941-retry-storm-hot-container-detected.yml verified via worktree wrapper vs live :3002"
  - item: "DONE WHEN: bench v2 inbox subset improves without fixture changes"
    status: partial
    note: "inbox recall unchanged 2/4 (i01/i02 qrels absent from top-30 pool AND not newest siblings — unfixable by consumer dedupe); i04 MRR improved; overall weaviate recall@5 0.833->0.875, d02 flipped. Residual filed as BEN-3793"
  - item: "fix belongs in consumer wrapper so all callers benefit (not bench query-time boost)"
    status: done
    note: "shared hit_dedupe.py consumed by MCP wrapper AND bench weaviate arm — identical post-processing, bench queries unchanged"

## Follow-ups filed

- BEN-3793 (queued): bench v2 recurring-event qrel staleness —
  group-aware qrel resolution.

lessons:
  - Weaviate SSOTDocument `title` is the file NAME (index-ssot.mjs), not the doc's YAML title — recurring-event dedupe must normalize filename-embedded dates/hashes, and `lastModified` is already a stored property the search API just wasn't returning.
  - The retrieval bench bypasses both the MCP wrapper and :3002/search (raw GraphQL for latency isolation) — consumer-side fixes need a shared module applied in both places or the bench won't reflect what agents see.
  - Keep-newest dedupe can never surface a qrel that isn't the newest sibling — for recurring-event known-item benches, misses may be qrel-staleness, not retrieval failures; check whether the qrel is even in the candidate pool before treating a miss as a ranking bug.
  - Dir-scoping dedupe groups (normalized title + parent dir) is the cheap guard against collapsing distinct same-name files (server.py/README.md) while still merging producer siblings.
