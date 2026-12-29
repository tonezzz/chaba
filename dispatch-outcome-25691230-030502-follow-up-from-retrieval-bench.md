# Dispatch outcome — weaviate-ada-cms-pages-coverage-dual-sto-5c5a49 (attempt 2)

## What happened

Attempt 1 (tony-omen, 2026-12-29 21:42) died in ~15s wall clock — infra
crash, no work product. This run (tony-dell) did the decision work.

Verified live state:
- KNB-3664 (`weaviate-ssotdocument-corpus-expansion-i-72f11d`): code
  **landed** — PRs #508/#511/#517 on master. First full incremental index
  run launched 12-29 ~21:38 (14,362 docs / ~100k+ chunks); still RUNNING —
  SSOTDocument count grew 47,317 → 47,905 (~150 objects/min) during this
  session.
- Weaviate :8084 classes: SSOTDocument, TradingVerdict, GeminiTest,
  YomiMessage — **no CMS class** (confirmed via /v1/schema).
- mddb :11027 healthy; ada-cms-pages exportable via `POST /v1/search`
  pagination. Collection census: ada-cms-pages >1000 (cap; card says 2075),
  -kk 168, -kk-dev 19, -mn 10.
- Bench fixture already carries the 12 cms-subset queries with qrels;
  bench script already reports them mddb-only.

## Deliverables

- **Decision doc** (committed on this branch):
  `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`
  — records option analysis, verified state, verdict **(c) bench-first
  confirmed**, pre-registered a/b decision rule, and the embedder-
  asymmetry caveat (MiniLM en-centric vs bge-m3 multilingual → bench must
  add kk/mn queries).
- **Follow-up card filed**: `weaviate-cms-pages-bench-arm-mddb-export`
  (MEM-3691, auto-queued) — one-shot mddb export → weaviate `CMSPage`
  class → extended bench → a/b verdict. Spec carries the gate: wait for
  the KNB-3664 indexer first run to finish.
- **Board request raised** on this card asking Tony to confirm (c) vs
  (a)/(b), suggested (c) — the spec's "DECISION NEEDED" is his to
  authorize; my recommendation + full analysis are on the card.

## Result

Decision recorded as (c) pending Tony's one-word confirm. Ordering note:
KNB-3664's *code* has landed — "defer until KNB-3664" now means "wait for
the indexer run to finish", which MEM-3691's spec enforces. No weaviate
class was created and no mddb data was touched — measurement only, per
the bench-before-build rule.

## How to verify

- `git show` this branch → decision doc yml.
- Card comms + open request on
  `weaviate-ada-cms-pages-coverage-dual-sto-5c5a49` (board-api).
- MEM-3691 queued with the gated bench-arm spec.
- `curl :8084/v1/schema` → still no CMS class (nothing built).

spec_coverage:
  - item: "Analyze options (a) sync-job / (b) stay-mddb / (c) bench-first and recommend ordering"
    status: done
    note: "docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml — verdict (c) with verified state + pre-registered decision rule"
  - item: "DECISION NEEDED: confirm (c) ordering or pick (a)/(b) now"
    status: partial
    note: "recommendation (c) recorded + board request raised for Tony's authoritative confirm; card stays open pending his answer — decision cards are his to ratify"
  - item: "After KNB-3664 ships, extend fixtures/bench-retrieval with a cms-pages weaviate arm → bench → build sync job (a) or close (b)"
    status: not-done
    note: "delegated to MEM-3691 (weaviate-cms-pages-bench-arm-mddb-export, queued) — gated on indexer first-run completion (still in flight: SSOTDocument 47.9k objects and climbing at decision time); running it now would contend for the embed service and double dispatch runtime for a multi-hour ingest+bench"

lessons:
  - "/v1/search on mddb caps each response (1000 docs observed on ada-cms-pages) — always paginate by offset; collection census probe is one POST per collection."
  - "KNB-3664 'lands' in two senses: code merged ≠ indexer run finished — check Aggregate count drift before benching weaviate (was +588 objects/4min mid-run)."
  - "Decision cards: record the recommendation + verified state in a jobs/ doc, file the follow-up work card, and raise the board request — the request is the authoritative confirm channel, the doc is the trail."
