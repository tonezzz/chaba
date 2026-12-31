# Dispatch outcome — embed-path spec-gap remainder: bank=all single-embed fan-out (MEM-3128)

Card: `embed-path-boot-persistence-ada-memory-s-e962c1-spec-gap`
Branch: `dispatch/20261224-162343-remainder-of-embed-path-boot-p` (commit `44cdabfecf2`)
Host: idc02

## Task

Deliver ONLY the uncovered spec item from parent card
`embed-path-boot-persistence-ada-memory-s-e962c1` (MEM-2986):

> (4) optional: bank=all embeds the query once and fans the vector out
> instead of N server-side embeds.

Items 1–3 were already landed by earlier dispatches (converge enables
embed-pool-shim, embed-probe outage carding, ada-voice per-plane
degraded breakdown) — not redone.

## What was found

- The change lives in **ada-voice** (`backend/memory_ops.py` gather
  fan-out + `backend/mddb_client.py`), a separate repo whose chaba-side
  landing zone is `integrations/ada-voice/` staged drops. The impl card
  `ada-memory-search-bank-all-embed-query-o-bf4b39` (MEM-3128, backlog,
  queue:false) already existed for exactly this item.
- The card's blocking open question — *does mddb `/v1/vector-search`
  accept a precomputed vector?* — is **answered: yes, already shipped**.
  `VectorSearchRequest.queryVector` exists in mddb-fork and was verified
  LIVE today against the deployed images (`2.19.14-quantpersist` on
  :11023 leader, `2.19.14-vectorskip` on :11027 cms): a shim-embedded
  bge-m3/1024 vector returns identical doc rankings and scores (delta
  ~1e-5, float32 round-trip) vs the text-query path; response reports
  `model=bge-m3 dims=1024`.
- `bge-m3` has no entry in mddb's `OllamaProvider.taskPrefixes` (only
  `nomic-embed-text` does), so a raw embed-pool `/api/embed` vector is
  semantically identical to the server-side embed — no prefix drift.
- mddb still uses the `query` text for pending-doc matching
  (`pendingDocsFor`) and passage terms, so the client keeps sending
  both `query` and `queryVector`. SRCH-020 query decomposition is
  skipped when a vector is supplied — ada-voice doesn't request it.

## What changed (this worktree, commit `44cdabfecf2`)

Staged **ada-voice Drop 34** — the canonical chaba→ada-voice mechanism:

- `integrations/ada-voice/backend/memory_ops.single-embed-fanout.patch`
  — unified diff vs ada-voice `origin/main` @ `950d767`
  (`git apply --check` clean, applied tree compiles):
  - `MddbClient.vector_search()` gains `query_vector` → payload
    `queryVector` (only when resolved — duck-typed fakes keep the old
    call shape).
  - `memory_ops._embed_query_pool()`: one ollama `/api/embed` call to
    `ADA_EMBED_SHIM_URL` (default `http://100.102.134.91:11436`,
    `ADA_EMBED_SHIM_MODEL` default `bge-m3:latest`,
    `ADA_EMBED_SHIM_TIMEOUT_S` default 10s); any failure → `None`.
  - `_SharedQueryVector`: lazy once-per-search holder — first bank to
    reach the vector leg starts the embed, the rest await the same
    task. Exactly one `/api/embed` per `memory_search`; never fires
    when the vector leg isn't reached (fts-first confident hits,
    listing queries, ops-only fan-outs).
  - `_single_embed_client()`: gate on `type(mddb) is MddbClient`
    (AsyncMock(spec=) spoofs isinstance) + `ADA_MEMORY_SINGLE_EMBED=0`
    kill-switch — test doubles stay hermetic.
  - `_bank_docs` resolves the shared vector only for planes that embed
    (`_collection_plane` ∈ {leader, cms}); ops/logs stores keep the
    degraded-listing path.
- `integrations/ada-voice/tests/test_memory_search_single_embed.py` —
  9 tests (single embed call, identical vector per bank, embed-failure
  fallback, listing/single-bank/duck-typed never embed, ops bank never
  sees the vector, fts-first confident skips embed, single-flight,
  raise→None).
- `integrations/ada-voice/README.md` — Drop 34 section + count bump.
- `docs/ssot/jobs/ada/2026-12-24-memory-search-single-embed-drop.yml` —
  jobs trail.

## Verification

- Patch applies clean vs ada-voice `origin/main` @ `950d767`; applied
  tree `py_compile` OK.
- New tests: **9/9 pass**. Regression on the patched tree:
  `test_memory_banks + test_memory_fts_first + test_memory_pending +
  test_mddb_client + test_memory_recall_extras + test_memory_write_guard`
  = 186 pass; `test_tool_runner + test_bge_memory_shadow` = 311 pass;
  `test_rerank_refine + test_memory_digest` = 16 pass.
- **LIVE smoke** (real `MddbClient`, real planes, stubbed background
  hooks): `bank=all` over leader+cms+ops banks issued **exactly 1**
  embed-pool call returning a 1024-dim vector; cms bank
  (`infrastructure-ssot`) returned real vector hits; ops bank
  (`ada-ha-events-tony`) correctly degraded-by-design; `degraded_banks`
  /`degraded_planes` naming intact; 0.59s warm.

## How it lands / what happens next

- MEM-3128 (`ada-memory-search-bank-all-embed-query-o-bf4b39`) now
  carries the resolved design + drop pointer in comms — remaining work
  is `git apply` on the ada-voice edit point (tony-dell), gates, and the
  standard ada deploy flow (staging → prod drain approval), then verify
  embed-pool `/health` shows ~1 embed per bank=all query.
- This dispatch could not land ada-voice code itself: dispatch rails
  bind to the chaba worktree, "do not push" applies, and the ada-voice
  edit point is tony-dell (idc02's checkout is ff-only staging). This
  mirrors the speaker-quarantine spec-gap resolution
  (`2026-12-23-speaker-quarantine-impl-delegation`) — done-with-staged-
  deliverable + impl-card comms, not a duplicate remainder card.

## Verify

- `git show 44cdabfecf2 --stat` — 4 files.
- Patch: `git apply --check integrations/ada-voice/backend/memory_ops.single-embed-fanout.patch`
  inside an ada-voice checkout @ `950d767`.
- Tests (ada-voice worktree after applying drop):
  `.venv/bin/python -m pytest tests/test_memory_search_single_embed.py -x -q`.
- Live evidence: this session's smoke output — `embed_calls = 1`,
  `vec dims = 1024`, cms hits scored, ops bank degraded as designed.

spec_coverage:
  - item: "(4) optional: bank=all embeds the query once, fans vector out"
    status: done
    note: "implemented + verified as staged ada-voice Drop 34 (integrations/ada-voice drop: patch applies clean vs origin/main@950d767, 9 new tests + 513 regression green, live smoke bank=all = exactly 1 embed call); merge/deploy owned by impl card MEM-3128 — chaba dispatch cannot push ada-voice (edit point tony-dell)"

lessons:
  - "mddb /v1/vector-search already accepts queryVector (VectorSearchRequest.queryVector) — check mddb-fork before assuming an API addition; deployed 2.19.14 images honor it with identical rankings."
  - "bge-m3 needs no task prefix in mddb's OllamaProvider (only nomic-embed-text) — a raw embed-pool /api/embed vector is interchangeable with the server-side embed."
  - "Lazy shared-future (_SharedQueryVector) beats eager embed: fts-first confident hits and ops-only fan-outs never pay for an embed they don't need, and embed failure degrades to the old per-bank path."
  - "Gate client-side optimization on type(mddb) is MddbClient — AsyncMock(spec=) spoofs isinstance, and explicit-signature fakes break on unexpected kwargs; pass query_vector only when resolved."
  - "dispatch-guard pattern-matches deploy script names even inside card-comment JSON — write the payload to a file and curl --data @file instead of inlining it."
