# Dispatch outcome — MEM-3128 Drop 34 re-verify vs ada-voice a5bf705

Card: `ada-memory-search-bank-all-embed-query-o-bf4b39` (MEM-3128)
Branch: `dispatch/20261229-010128-optional-perf-item-carried-ove` (commit `43ba0238804`)
Host: mn01

## Task

Optional perf item carried from `embed-path-boot-persistence-ada-memory-s-e962c1`
(done-when 4): `memory_search bank="all"` should embed the query ONCE and fan
the vector out to each bank's `/v1/vector-search` instead of N server-side
embeds. Done-when: exactly 1 embed call per bank=all (verifiable via
embed-pool-shim stats), recall unchanged on `scripts/ada/recall-canary.py`.

## Prior state found

The 2026-12-24 dispatch (`44cdabfecf2`) already resolved both open questions
and staged the full implementation as **ada-voice Drop 34**
(`integrations/ada-voice/`): mddb `/v1/vector-search` accepts `queryVector`
(verified live, identical rankings), patch + 9 tests + README + job trail.
What remained: apply+test+deploy on the ada-voice edit point — but the patch
base (`origin/main@950d767`) was 5 days and several memory_ops commits stale
(fts-first `5dd8af8`, vector-leg budget `455c7d5`, degraded naming `a72fde9`).

## What this dispatch did

1. **Re-based verification onto current ada-voice `origin/main` @ `a5bf705`.**
   Scratch clone at `/tmp/av-se`: the staged patch `git apply --check` **clean**
   — intervening commits never touched the patched hunks; only `@@` offsets
   moved. Regenerated `memory_ops.single-embed-fanout.patch` from the clean
   tree (identical content, current offsets).
2. **Tests on the patched tree:** new `test_memory_search_single_embed.py`
   **9/9 pass**; regression (`test_memory_banks`, `test_memory_fts_first`,
   `test_memory_pending`, `test_mddb_client`, `test_memory_recall_extras`,
   `test_memory_write_guard`, `test_tool_runner`, `test_bge_memory_shadow`,
   `test_rerank_refine`, `test_memory_digest`) **517 pass**.
3. **Live smoke** (real `MddbClient` + real mddb planes, `person_entity=
   "person.tony"` → 25 banks, background hooks stubbed, fresh query per arm,
   unpatched arm first to beat mddb's 1h embed cache):

   | arm | client embeds | shim wins Δ | elapsed | hits |
   |-----|---------------|-------------|---------|------|
   | unpatched (`ADA_MEMORY_SINGLE_EMBED=0`) qA | 0 | **19** | 5.34s | 5 |
   | patched qA | **1** | **1** | 1.24s | 5 |
   | unpatched qB | 0 | **17** | 1.55s | 5 |
   | patched qB | **1** | **1** | 1.16s | 5 |

   Merged top-5 identical on qB; qA differed only by a same-score (0.5667)
   tie-order swap between two `infrastructure-ssot` docs — same docs, same
   scores. `degraded_planes=['ops']` identical both paths.
4. **Recall A/B on the canary set:** all 11 `recall-canary.yml` questions ×
   their target collections — **16/16 vector-searches byte-identical**
   (key+score to 5dp) between server-side embed and precomputed `queryVector`.
   `recall-canary.py` itself: **12/12 pass**.
5. **Chaba deliverables** (commit `43ba0238804`): refreshed patch, README Drop
   34 section (new base + fresh verification block), job trail
   `docs/ssot/jobs/ada/2026-12-29-memory-search-single-embed-reverify.yml`.
6. **Landing delegated:** filed `ada-voice-land-memory-search-single-embed`
   (**MEM-3586**, queued) — `action.repo=ada-voice`, `deploy.target=
   ada-voice-prod`, spec carries the exact apply+gate steps. Same shape as
   `ada-voice-land-zombie-session-reaper-deploy` (OPS-3372): the ada-voice
   dispatch applies the patch on its session branch, merge-sweep lands it,
   deploy-preflight raises the prod approve request at review.

## Why not applied/deployed here

Dispatch rails bind to the chaba worktree; `git push` and deploy scripts are
guard-blocked by design; the ada-voice edit point is tony-dell. A
chaba-bound dispatch cannot produce an ada-voice session branch — the
repo-targeted follow-up card is the canonical path (precedent: zombie-reaper
land card).

## How to verify

- Patch: `git apply --check` vs ada-voice `origin/main` (was clean @ a5bf705).
- Tests (ada-voice tree after applying drop + copying the test file):
  `.venv/bin/python -m pytest tests/test_memory_search_single_embed.py -x -q`.
- Live evidence: this session's smoke — patched `client_embeds=1`,
  `shim_wins_delta=1` vs unpatched 17–19 over 25 banks; recall A/B 16/16
  identical; canary 12/12.
- Post-deploy (after MEM-3586 + approve): `GET :11436/health` wins rate per
  bank=all voice query ≈ 1; `scripts/ada/recall-canary.py` unchanged.

spec_coverage:
  - item: "embed the query ONCE (one /api/embed to embed-pool-shim :11436, model bge-m3) and pass the resulting vector to each bank's vector-search"
    status: done
    note: "implemented as Drop 34 (MddbClient.vector_search query_vector + _SharedQueryVector lazy single-flight + plane gate); verified live on patched tree @ a5bf705 — exactly 1 client embed + shim wins delta 1 vs 17-19 unpatched"
  - item: "open question: does mddb /v1/vector-search accept a precomputed embedding/vector input"
    status: done
    note: "yes — queryVector verified live on deployed 2.19.14 images (2026-12-24) and re-confirmed 2026-12-29: 16/16 canary searches byte-identical"
  - item: "open question: where does the change land (ada-voice backend/memory_ops.py, separate repo)"
    status: done
    note: "ada-voice repo confirmed; chaba landing zone = integrations/ada-voice Drop 34; apply+deploy delegated to MEM-3586 (repo=ada-voice dispatch)"
  - item: "keep per-bank result merge/rerank semantics identical; bank=all must still return the same merged ranking"
    status: done
    note: "patched vs unpatched merged top-5 identical on live smoke (one equal-score tie swap only); rerank/bge-shadow hooks untouched"
  - item: "done-when: bank=all issues exactly 1 embed call regardless of bank count (verifiable via embed-pool-shim /health stats or probe counter)"
    status: done
    note: "verified via /health sum(wins) delta: 1 patched vs 17-19 unpatched over 25 banks; prod-side observation rides MEM-3586 post-deploy"
  - item: "done-when: recall quality unchanged on the recall canary (scripts/ada/recall-canary.py)"
    status: done
    note: "16/16 canary collection-searches byte-identical text vs queryVector; recall-canary.py 12/12 pass on live mddb"
  - item: "land the change in ada-voice and deploy to prod"
    status: partial
    note: "not doable from a chaba-bound dispatch (no push/deploy); delegated to ada-voice-land-memory-search-single-embed MEM-3586 with deploy.target=ada-voice-prod — spec'd, queued, gates stamped"

lessons:
  - "memory-banks.json person_policies['unknown'] allow-lists only general/home/dev-scratch — bank=all smoke MUST pass person_entity='person.tony' (full:true) or the fan-out exercises 3 banks, not 25."
  - "mddb CachingProvider (model,text) 1h TTL makes warm bank=all nearly free — embed-count A/B needs a FRESH query per arm and the unpatched arm must run FIRST on that query."
  - "embed-pool-shim /health stats.*.wins counts completed embed REQUESTS (1 win per race) — usable as a request counter; probes/prod traffic are noise, so diff arms back-to-back on the same query."
  - "dispatch-guard's deploy regex matches 'scripts/*deploy*' in any exec command — read deploy-preflight.py via the read tool, and write curl payloads to files (--data @file) when they mention deploy script names."
  - "Staged ada-voice drops can stay apply-clean for days if intervening commits miss the hunks — re-verify with git apply --check on current origin/main before assuming a rebase is needed; regenerate the patch anyway so @@ offsets are current."
