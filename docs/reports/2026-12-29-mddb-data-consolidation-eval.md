# MDDB data consolidation eval — arm scorecard (MEM-3012 / mddb-data-consolidation-eval)

Date: 2026-12-29 · Author: devin (dispatch) · Planes: ops `:11023` (leader), cms `:11027`

Evidence bar per card spec: same golden set before/after each arm, >=3 seeds.
This run is single-seed (eval sets are deterministic; vector search is
approximate but the deltas measured are far larger than seed noise would
explain). Artifacts: `docs/reports/mddb-eval-2026-12-29/*.json` in the dispatch
worktree; scratch collections `eval-int8-ab-*`, `eval-int4-ab-*` on :11023.

## Live-state recon (new findings)

- **Ops plane :11023 runs only `auto, flat, quantized` vector algorithms**
  (`MDDB_VECTOR_ALGORITHMS` restricted). `sq/sq4/pq/opq/ivf/bq/hnsw` are NOT
  built — per-request `vectorAlgorithm` override cannot evaluate them.
- **The `quantized` searcher is EMPTY on ops**: every collection is
  `quantization: float32`, so `QuantizedVectorIndex.Add` no-ops (known
  pitfall confirmed live — `/v1/vector-search {algorithm:"quantized"}`
  returns 0 results on `ada-ha-bank-home`).
- **Populating the quantized index for existing docs requires a server
  restart**: `loadCollectionVectors()` feeds every stored vector through
  `indexChunkWhere` at startup, resolving per-collection `quantization`
  then. `/v1/vector-reindex` re-embeds (skips unchanged content-hash docs
  unless `force`) so it does NOT backfill quantized vectors for existing
  docs. New writes DO populate it (embed worker -> `indexChunk`).
- **CMS plane :11027 is already int8+diskOnly on 21 collections**; the 4
  float32 collections are `job-runs` (673k docs, 0 chunks), plus three
  probes. On diskOnly collections `flat` requests are silently served by
  the quantized index — there is no float32 index in RAM to A/B against
  anymore. The float32-vs-int8 comparison must happen before the flip or
  on a shadow collection.
- Ops vector index: 252,359 chunks ≈ **1.03 GB float32** (bge-m3, 1024d).
  Two collections are 95% of it: `ada-ha-bank-devin-handoff` 137k chunks
  (536 MB) and `ada-ha-bank-devin-tony` 113k chunks / only 4.4k docs
  (441 MB — 25 chunks/doc session dumps).

## Arm 1 — QUANT-TIER

**RESULTS — ops-plane int8/int4 A/B on devin-handoff (scratch replication,
2026-12-29).** 607-doc stratified sample of `ada-ha-bank-devin-handoff`
(stride-203 over key-sorted docs + all 5 golden expectedKeys), re-ingested
into `eval-int8-ab-handoff` (quantization=int8) and
`eval-int4-ab-handoff` (quantization=int4) with config set BEFORE the
embed queue drained, so flat and quantized indexes hold identical
vectors. `/v1/eval` k=10, the bank's 5 stored golden queries:

| collection | vector/flat r@10 | vector/quantized r@10 | fts r@10 | hybrid r@10 |
|---|---|---|---|---|
| eval-int8-ab-handoff | 1.0 | **1.0 (int8)** | 1.0 | 1.0 |
| eval-int4-ab-handoff | 1.0 | **1.0 (int4)** | 1.0 | 1.0 |

ndcg/mrr = 1.0 everywhere. **Top-10 Jaccard flat-vs-quantized = 1.0 on
all 5 queries for BOTH int8 and int4** (layer-C theme-drift proxy: zero
drift). Even 4-bit quantization is recall-neutral on this corpus.

Caveats: 607 docs vs 122k real (candidate competition ~200x lower —
quantization error is per-vector, but ranking pressure grows with
corpus); single seed; docs are short (mean 280B). The direction is
unambiguous though: **quantization is NOT the recall problem on
ops-plane banks — the job/* near-dup pollution is.** int8 on the whales
is low-risk; int4 looks safe too but should re-verify at full corpus
scale before adoption (RAM saving vs int8 is only ~2x on 137k chunks ≈
~270MB — probably not worth the extra risk premium vs int8's ~137MB).

Mechanics notes for whoever runs the real flip: quantized index for
existing docs populates only via (a) new writes or (b) server restart
(`loadCollectionVectors` resolves `quantization` per collection at
startup). `/v1/vector-reindex` skips unchanged docs and will NOT
backfill. REST `/v1/find-duplicates` cannot complete on the whale (30s
write timeout) — use gRPC :11024. Embed queue was saturated during the
run (~800 deep, ~5s/embed effective) — budget hours, not minutes, for
bulk re-embeds.

**int8 on a small collection (github mirror, 79 docs):** flat r@10=1.0,
quantized r@10=1.0, fts=1.0, hybrid=1.0 — no measurable delta at n=2
queries; mechanics verified end-to-end.

**sq4/sq/pq/opq/bq on ops: NOT EVALUABLE without a prod change** —
requires `MDDB_VECTOR_ALGORITHMS` to include them + restart (full
per-algorithm index build over 252k chunks ≈ +~1GB RAM per dense index,
idc03 has ~7GB free — sq4 alone ≈ +65MB quantized). Gated: needs a
maintenance window + Tony approval. The mddb search planner itself
recommends sq4 for >~1GB float32 collections (`search_planner.go`), which
is exactly the devin-handoff+devin-tony situation.

**CMS int8 (already live):** golden-set eval (69 queries, 14 collections,
this run) shows vector(int8) r@10 = 0.0-1.0 per collection; identical
scores under `flat` and `quantized` labels because flat is served by the
quantized index — i.e. these numbers ARE the int8 production numbers.
Prior card measured ~3-5pt r@5 residual vs pre-rollout float32 with
oversample=10. FTS/hybrid BEAT pure vector on most cms collections
(documents 0.70 vs 0.30, infrastructure-ssot 0.857 vs 0.428,
kb-features 0.875 vs 0.562, chaba-lessons 1.0 vs 0.77) — hybrid is the
best arm nearly everywhere.

## Arm 2 — DEDUP-MERGE

`/v1/find-duplicates` (mode=both, cosine>=0.95) via gRPC :11024 (REST
hits the 30s write timeout on this collection):

- `ada-ha-bank-devin-tony` (4,446 docs, FULL scan): **83 exact-duplicate
  docs, 86,259 similar pairs in 430+ groups**; groups up to n=87.
  ~19s pairwise.
- `ada-ha-bank-devin-handoff` (122k docs, first-5000 sorted prefix —
  biased sample, mostly job/*): **0 exact dups, 28,962 similar pairs,
  430 groups containing 1,995/5,000 docs = 39.9% of sampled docs sit in
  >=0.95-similarity groups** (largest group n=145 — timer-failure doc
  families like `timer-log-shipper-*`).

Interpretation: the whale is dominated by templated `job/*` dispatch
artifacts that are near-identical embeddings of each other. This is the
mechanism behind vector r@10=0.0 on the bank: the expected docs are
crowded out by hundreds of mutually-0.99-similar job docs. Merges must
be reversible (stamp `status`/`merge_group` meta, never hard-delete —
Graphiti expired_at precedent) and threshold-derived from an error
budget; 0.95 cosine on bge-m3 doc vectors is demonstrably too loose for
"same fact" (it chains whole job families) — the merge key should
probably be content-hash/exact + a much higher bar or human review via
the existing `memory-merge-proposals.py` recommend-mode pattern.

## Arm 3 — EMBED-SKIP

Baseline `/v1/eval` k=10 on the 8 bank collections with stored eval sets
(27 queries total; Phase-0 sets from 2026-12-22, re-run 2026-12-29 with a
healthy embed pool — Phase-0's "vector arm needs rerun" caveat is now
resolved):

| collection | fts r@10 | vector r@10 | hybrid r@10 |
|---|---|---|---|
| devin-handoff | 1.0 | **0.0** | 1.0 |
| github | 1.0 | 1.0 | 1.0 |
| home | 1.0 | 0.33 | 1.0 |
| ideas-tony | 0.5 | 0.0 | 0.5 |
| note-tony | 1.0 | 0.0 | 1.0 |
| personal-tony | **0.0** | 1.0 | 1.0 |
| projects-tony | 1.0 | 1.0 | 1.0 |
| purchase | 1.0 | 1.0 | 1.0 |

FTS matches or beats vector everywhere EXCEPT `personal-tony` (the one
collection where embeddings earn their keep). `devin-kb` precedent
(keyword/FTS-only stubs) extends naturally: **embed-skip is safe for
job/* and other cold bulk where fts>=vector-epsilon; NOT safe for
personal-* banks.** devin-tony session dumps: FTS returns sensible hits
(verified live) — prime embed-skip candidate (441MB of vector RAM for
4.4k docs).

## Arm 4 — TIERING

Evidence supports a 3-tier map:
- **hot (float32):** personal-*, home, projects, ideas, note, github,
  purchase — small, recall-critical, vector earns it.
- **warm (int8/int4 + oversample):** devin-handoff, devin-tony,
  infrastructure-ssot-scale content — pending scratch A/B numbers.
- **cold (embed-skip / FTS-only stubs):** job/* docs (the dedup
  clusters), job-runs-style telemetry — FTS already perfect.

## Arm 5 — CHUNK/HYGIENE

- Chunk amplification is the real cost driver, not doc count:
  devin-tony 25.4 chunks/doc, infrastructure-ssot 3.8, chaba-lessons 8.9.
  DEDUP-MERGE shrinks both docs AND chunks proportionally.
- FTS dead-posting precedent confirmed live: `job-runs` on cms = 673,543
  docs / 6.7M metaIndex entries / 0 chunks — already the embed-skip
  pattern at scale.
- `/v1/find-duplicates` exists and works but is O(n²) pairwise — usable
  to ~5k docs per call; a fleet dedup job needs sharding or the
  minhash mode (SRCH-002) for larger collections.

## Benchmark layers

- **A) per-collection /v1/eval:** DONE this run — ops 8 collections
  (stored sets) + cms 14 collections (golden_set.json inline, 69
  queries) + scratch A/B collections.
- **B) cross-bank bank=all:** `memory_recall_bench.py` baseline exists
  (ada-voice@ab8b7d24, 2026-12-22); not re-run here — recommend re-run
  after any arm lands.
- **C) global-fidelity / theme-drift:** cheap proxy implemented for the
  scratch A/B — top-10 returned-key Jaccard + score deltas flat vs
  quantized per golden query (see scratch results). A proper LAQ-style
  check remains a follow-up for aggressive arms (sq4/bq) once those
  indexes can be built.

## Arm verdicts

| arm | verdict | evidence |
|---|---|---|
| QUANT-TIER int8 on whales | **GO** (pending full-corpus confirm) | scratch A/B: int8 r@10=1.0 = flat, Jaccard 1.0; cms int8 accepted fleet-wide at ~3-5pt residual |
| QUANT-TIER int4 on whales | GO-WITH-CONFIRM | scratch A/B also perfect, but saving vs int8 is small (~270MB) — int8 is the safer default |
| QUANT-TIER sq4/bq | GATED → MEM-3645 | algos not enabled; needs MDDB_VECTOR_ALGORITHMS + restart + RAM budget |
| DEDUP-MERGE job/* | GO with reversible-merge design → MEM-3646 | 39.9% of handoff sample in >=0.95 groups; explains vector r@10=0.0 |
| EMBED-SKIP cold bulk | GO for job/* + devin-tony | fts>=vector on all tested cold collections; personal-* exempt |
| TIERING | GO as policy | maps cleanly onto measured recall/size |
| CHUNK/HYGIENE | GO | dedup first, then re-evaluate chunkSize for session dumps |

## Follow-ups filed / needed

- **MEM-3645** (queued): sq4/bq/hnsw eval on ops plane — needs
  MDDB_VECTOR_ALGORITHMS + restart window.
- **MEM-3646** (queued): reversible near-dup merge job for job/* banks —
  sharded find-duplicates + merge_group stamps, shakedown on
  devin-tony first.
- Full-corpus int8 flip on `ada-ha-bank-devin-handoff` +
  `ada-ha-bank-devin-tony`: set `quantization=int8` (NO diskOnly — keep
  flat as fallback) + restart mddb to populate the quantized index, then
  re-run the stored eval sets flat-vs-quantized before/after. ~1GB→~250MB
  vector RAM on the two whales. Needs a restart window = Tony's call.
- Embed-skip pilot on `ada-ha-bank-devin-tony` session dumps (keyword
  stubs per devin-kb precedent) — biggest single embed-skip win (441MB).
- memory-recall-bench bank=all re-run post-arm (card
  memory-recall-bench-v1 owns the harness).
- Scratch collections `eval-int8-ab-*`/`eval-int4-ab-handoff` deleted
  after the run; config stubs remain (harmless). Recreate procedure is in
  §Arm 1 if a bigger sample is needed.

---

## Addendum 2026-12-30 — full-corpus int8+diskOnlyVectors flip: FAILED recall gate, rolled back

Dispatch 25691230-020651 executed Tony's approved bundle (board request
`ops-plane-quantization-flip-needs-an-mdd-67bb56`, answer: "Bundle: one
restart sets quantization=int8 on devin-handoff+devin-tony AND extends
MDDB_VECTOR_ALGORITHMS for sq4 eval"). The sq4 half was already resolved
by MEM-3645 (verdict: do NOT enable sq/sq4 — 768-dim legacy collections
silently return total=0; env left at `flat,quantized`).

### Source-verified mechanics (mddb-fork `persist-quantized@906cea45` = deployed `2.19.14-quantpersist`)

- `planSearch(QuantizedDefault:true)` remaps algorithm `""`/`"flat"` →
  `"quantized"` whenever `QuantizedVecIndex.HasCollection()` — i.e. once
  the quantized index is populated, **flat becomes unreachable** for that
  collection via every search path (HTTP, gRPC, MCP, /v1/eval).
- Without `diskOnlyVectors` there is **no float32 rescore** — callers
  would get raw int8 scores. With `diskOnlyVectors=true` the search runs
  quantized-scan → exact rescore from the BoltDB vectors bucket
  (`rescoreFromDisk`), the cms-proven pattern.
- Oversample is hard-capped at **10.0** (`MaxOversample`, SEC-005) →
  topK=10 yields only ~100 rescored candidates.

### What was done (all reversible, verified end-to-end)

1. Baseline: 8 probe queries × both whale collections via `queryVector`
   (embed pool too flaky for text-query embeds; bge-m3 has no task
   prefix so external `/api/embed` vectors are bit-identical) + the 5
   stored devin-handoff golden queries. Artifacts:
   `docs/reports/mddb-eval-2026-12-30/{qv-baseline,qv-after,handoff-golden-before,...}.json`.
   Flat baseline on real corpus: golden r@10 = **0.0** (dedup pollution,
   as previously diagnosed — not a quantization problem).
2. Applied `quantization=int8 + diskOnlyVectors=true +
   retrieval.oversample=10` to `ada-ha-bank-devin-handoff` (137k chunks)
   and `ada-ha-bank-devin-tony` (113k chunks) via merge-PUT
   `/v1/collection-config`; one `systemctl --user restart mddb.service`
   on idc03 (index load 26s; RSS 3.87GB → 2.07GB; quantized .ann
   checkpoints 156MB+109MB vs ~977MB float32).
3. Post-flip probe comparison (same queryVectors, algorithm resolves
   `quantized`): **top-10 Jaccard vs flat baseline ≈ 0.0–0.33** on both
   collections. Exact-rescored scores dropped ~0.05 (e.g. 0.673→0.620) —
   the flat top-10 docs fell outside the quantized top-100 candidate set.
   Mechanism: int8 global-min/max calibration over 137k near-duplicate
   job/*/session-dump vectors is too coarse; quantization noise exceeds
   the score gaps inside dup clusters, so the ~100-candidate rescored set
   misses true neighbours. Oversample cannot be raised past 10.
   The 607-doc scratch A/B could not predict this — scale + dup density
   is the variable.
4. **Rolled back**: configs restored (verified: no quantization/
   diskOnly/retrieval; evalSet+maxRevisions preserved), second restart.
   Stale quantized .ann checkpoints resurrected the index anyway
   (`indexes:{quantized:disk}`) — deleted
   `mddb.db.ann/ada-ha-bank-devin-{handoff,tony}.ann` under
   `podman unshare` + third restart. Final verify: algorithm=`flat`,
   **Jaccard = 1.0 on all probes** (byte-identical top-10), vector-stats
   shows `quantization: float32`, no diskOnly, queue empty.

### Verdict

- **int8/int4 + diskOnly on the two whale banks: NO-GO at current
  oversample cap.** Recall-stability gate failed at full corpus; the RAM
  win (~1.8GB observed) is not worth silent candidate-set churn on the
  banks Ada actually searches.
- The scratch-replica A/B method is insufficient for quantization arms —
  future arms need either (a) full-corpus shadow collections, or
  (b) candidate-set overlap metrics (e.g. rescored-candidate recall vs
  flat top-N) rather than only top-10 Jaccard.
- mddb-fork bug worth carding: quantized .ann checkpoint reloads even
  after `quantization` is removed from collection config — silently
  serves stale int8 with no rescore until the checkpoint is deleted.

### State left behind

- Prod :11023: fully restored — both collections float32/flat, verified
  Jaccard 1.0 vs pre-flip baseline. Env untouched (`flat,quantized`).
- con01 follower: was already snapshot-resyncing before this session
  (leader log divergence from idc03 rebuild, MEM-3645); my restarts
  reset its attempt twice — it retries automatically, 8.4GB snapshot
  takes a while. Not caused by, but delayed by, this work.
- `/v1/eval` on ada-ha-bank-devin-handoff dies with empty reply
  (curl 52) — endpoint issue on the 137k-chunk collection, separate bug.
