# MDDB Efficiency Assessment — 2026-11-30

**Scope:** read-only assessment of the live MDDB instance reported at `/app/data/mddb.db`
(mode `wr`, but only read tools were used). No documents, revisions, embeddings, configs,
indexes or backups were created, changed or deleted.

**Report date:** 2026-11-30 (data captured same day). **Baseline window for gain stats:** 2026-11-01 → 2026-11-30 (30d).

---

## Executive summary

| Metric | Value | Read |
|---|---|---|
| Database size | **19,833,298,944 B (18.47 GiB)** | Large but well below the 69.9 Gib ops-DB reviewed on 2026-11-24 |
| Collections | 64 | 61 explicit configs; 3 unconfigured; 1 stale config (`host-logs`) |
| Documents / revisions | 179,737 / 217,630 (ratio **1.21** overall) | 19 collections individually exceed 3x |
| Meta index rows | 1,281,437 (**7.13 / doc**) | Metadata is rich, not the bloat driver |
| Embeddings (vector_stats sum) | 183,682 | ~3,945 more than document count — almost entirely orphaned collections |
| Embedding job state | 1,371 completed, **74 failed**, 2 pending, progress 99.85% | Small but persistent failure tail |
| Retrieval gain, 30d | 3,664 searches; **14,119,184 tokens returned; 0 avoided; 0 fragment hits** | **No token savings at all** — passage retrieval is not paying off |
| Vector algorithm observed | **flat on 100% of searches (3,626)**; no HNSW/ANN; fusion used once (`alpha`) | Flat scan is fine at <10k vectors, wasteful at 155k–159k |
| Schemas / automations / webhooks / curation rules / geo collections | **0 / 0 / 0 / 0 / 0** | No platform-side guardrails or lifecycle automation |

**Top findings, in order of impact:**

1. **Zero retrieval savings despite ~1.06 GiB of vectors in the 11 profiled collections alone.** Every one of 3,664 searches returned whole documents (9,461 document hits, 0 fragment hits), so `tokensAvoided = 0` and `savedPercent = 0`. The advisor explicitly recommends `retrievalMode: chunk` for the two long-form collections and `retrievalProfile` for all 11 — none is configured.
2. **A single collection dominates the database.** `ada-ha-bank-devin-handoff` holds 154,698 docs (86% of all docs) and 173,030 revisions, with 158,821 embedded fragments. It is the only collection where the advisor recommends quantized (`sq`) vector search.
3. **3,317 orphaned embeddings** sit in 7 collections with zero surviving documents; `infrastructure-ssot` alone has 2,996 vectors and 108 revisions with 0 documents.
4. **19 collections have >3x revision/doc ratios**, including 5-digit histories (`devin-handoff` 173k, `devin-tony` 17.9k) despite `maxRevisions` configured at 10–20 — retention is configured but not reflected in the stored history.
5. **74 failed embeddings / 2 pending**, plus 10 under-embedded and 10 over-embedded collections — embedding coverage drifts in both directions.
6. **No operational automation at all:** no schemas, automations, webhooks or curation rules; retention depends on external timers that the prior review found silently timing out and exiting 0.

---

## Baseline (source: `get_stats`, `vector_stats`, `get_indexing_status`, `get_gain`, `geo_stats`)

| Item | Value |
|---|---|
| DB path / size | `/app/data/mddb.db` — 19,833,298,944 bytes (18.47 GiB) |
| Mode | `wr` (read-only calls used for this report) |
| Collections / total docs / total revisions / total meta indices | 64 / 179,737 / 217,630 / 1,281,437 |
| Vector provider / model / dimensions | `bge-m3` / `bge-m3` / 1024, enabled |
| Embedding queue | completed 1,371 · failed 74 · pending 2 · metadata pending 0 · progress 0.99854 · provider `bge-m3` · `indexed: false` |
| Gain, 30d | searches: vector 3,626 · fts 36 · hybrid 1 · cross 1 (total 3,664); algorithms: flat 3,626 · tfidf 36; fusion: alpha 1; tokens returned 14,119,184; tokens avoided 0; fragment hits 0; document hits 9,461; saved 0% |
| Configs | 61 total, all `type: default`; `maxRevisions` 10 (most), 20 (11 collections), 50 (`ada-cms-pages`); `chaba-lessons` also carries a 3-case `evalSet` |
| Schemas / automations / webhooks / curation rules | `[]` / `rules: [] total 0` / `[]` / `rules: [] total 0` |
| Geo | `ready: true`, `collections: {}` — no geo-enabled collection |

---

## A. Storage

### A.1 Size and where it goes

- 18.47 GiB database, 179,737 documents, 217,630 revisions, 1,281,437 meta-index rows.
- `ada-ha-bank-devin-handoff` is 86% of documents and 79% of revisions on its own. A further four collections exceed 3,000 docs (`scenario-reports` 7,661, `events-tony` 5,820, `device-telemetry` 3,568, `devin-tony` 3,154).
- From `search_advisor` profiles, estimated vector bytes across just 11 profiled collections are **~1.06 GiB** (1024-dim float32 × embedded fragments): `devin-handoff` ~620 MiB and `devin-tony` ~299 MiB account for ~87% of that. Vectors are therefore a minority of file size; document bodies, revision history and meta indices dominate.
- Meta indices average 7.13 rows per document and peak at 10 per document in the largest collections — metadata is rich (see § Meta richness), not pathological.

### A.2 Revision bloat — 19 collections above 3x

Highest ratios (revision_count / document_count):

| Collection | Docs | Revisions | Ratio | Config maxRevisions |
|---|---:|---:|---:|---:|
| ada-ha-bank-personal-testo | 1 | 10 | 10.0 | 10 |
| ada-cms-pages | 15 | 148 | 9.87 | 50 |
| ada-ha-recall-summary-shared | 12 | 109 | 9.08 | 10 |
| host-logs-state | 15 | 133 | 8.87 | 10 |
| ada-ha-bank-github | 79 | 640 | 8.10 | 10 |
| ada-ha-bank-ideas-tony | 38 | 292 | 7.68 | 10 |
| ada-ha-bank-dev-scratch | 1 | 7 | 7.00 | 10 |
| ada-ha-bank-general | 372 | 2,163 | 5.81 | 10 |
| ada-ha-bank-devin-tony | 3,154 | 17,932 | 5.69 | 20 |
| ada-ha-bank-personal-tony | 239 | 1,236 | 5.17 | 10 |
| ada-ha-bank-personal-nhong | 11 | 55 | 5.00 | 10 |
| ada-ha-bank-projects-tony | 164 | 810 | 4.94 | 10 |
| ada-ha-bank-personal-kk | 107 | 495 | 4.63 | 10 |
| ada-ha-bank-home | 34 | 138 | 4.06 | 10 |
| ada-cms-automation | 1 | 4 | 4.00 | 10 |
| ada-ha-recall-summary-kk | 88 | 304 | 3.45 | 10 |
| ada-ha-bank-purchase | 49 | 168 | 3.43 | 10 |
| ada-ha-actions-kk | 34 | 110 | 3.24 | 10 |
| ada-ha-bank-people | 80 | 251 | 3.14 | 10 |

Also material in absolute terms despite a low ratio: `devin-handoff` 173,030 revisions at 1.12x.

`maxRevisions` is configured for 61 collections but the stored histories far exceed it in the 19 rows above — the setting is not being enforced on existing rows (either it applies only to new writes or the prune path is not running for these collections). This is the single largest controllable source of storage growth.

### A.3 Empty and abandoned collections

Four collections have **0 docs and 0 revisions** but still hold 43 embeddings:

| Collection | Docs | Revisions | Embedded vectors |
|---|---:|---:|---:|
| chaba-docs | 0 | 0 | 25 |
| ada-cms-pages-kk | 0 | 0 | 12 |
| chaba-architecture | 0 | 0 | 4 |
| chaba-archive | 0 | 0 | 2 |

Three collections have revisions but no documents (orphan history): `infrastructure-ssot` (108 revisions, 2,996 embeddings), `documents` (22 revisions, 274 embeddings), `ada-cms-pages-kk-dev` (1 revision, 4 embeddings).

### A.4 Freelist / compaction — prior review (different instance, same risk pattern)

The prior fleet review `mddb-storage-review-2026-11-24.md` found its **mddb-ops** file at 69.88 GiB with ~16.8M free pages encoded in the bbolt freelist (~85% of 19.79M pages), i.e. ~11–15 GiB live data. It attributed the growth to pruned `host-logs` and prescribed `prune-old-docs.py --dry-run` then offline `bbolt compact` (Procedure C, `.pre-compact` rollback), scheduled 2026-11-29 05:00 +07. The companion benchmark `mddb-storage-benchmark-2026-11-24.md` recorded a 50 GiB review threshold (heuristic, not SSOT) and a `mddb-cms` backup-generation drift warning.

That review targets **mddb-ops**, not the instance measured here (18.47 GiB). It is cited as the established fleet pattern: bbolt does not return freed pages to the filesystem, so a DB full of replaced revisions and deleted documents can keep a file far larger than its live data. No freelist metric is exposed by the read-only MDDB tools used here, so the current instance's free-page ratio is **not measured** — it needs an offline `bbolt` page-stat/compact estimate under the same maintenance gates. Do not assume the 85% figure transfers to this DB.

---

## B. Embedding coverage

### B.1 Orphaned embeddings (document_count = 0, embedded_documents > 0)

7 collections, **3,317 vectors with no surviving document**:

| Collection | Embedded vectors | Revisions |
|---|---:|---:|
| infrastructure-ssot | 2,996 | 108 |
| documents | 274 | 22 |
| chaba-docs | 25 | 0 |
| ada-cms-pages-kk | 12 | 0 |
| chaba-architecture | 4 | 0 |
| ada-cms-pages-kk-dev | 4 | 1 |
| chaba-archive | 2 | 0 |

These cannot be retrieved as documents and are pure index/storage overhead. `infrastructure-ssot` alone is 90% of the problem.

### B.2 Under-embedded (embedded < total)

10 collections. Small deltas in aggregate (≈51 vectors) but meaningful per collection:

| Collection | Docs | Embedded | Missing |
|---|---:|---:|---:|
| ada-ha-bank-devin-handoff | 154,698 | 154,696 | 2 |
| ada-ha-bank-github | 79 | 64 | 15 |
| ada-ha-bank-general | 372 | 361 | 11 |
| ada-ha-bank-purchase | 49 | 36 | 13 |
| ada-ha-bank-personal-tony | 239 | 226 | 13 |
| ada-ha-bank-home | 34 | 28 | 6 |
| ada-ha-bank-note-tony | 42 | 41 | 1 |
| ada-ha-bank-people | 80 | 79 | 1 |
| ada-ha-bank-projects-tony | 164 | 163 | 1 |
| ssot | 1 | 0 | 1 |

The largest collection's 2 missing vectors are negligible; the 15/11/13 gaps in the small `bank-*` collections are proportionally large (19–27% missing) and reduce recall there.

### B.3 Over-embedded (embedded > total)

10 collections. Small ones point to stale vectors left behind after document deletion; large ones reflect chunk/fragment counting in the vector store:

| Collection | Docs | Embedded | Excess |
|---|---:|---:|---:|
| ada-cms-pages | 15 | 529 | +514 |
| ada-ha-scenario-reports | 7,661 | 7,740 | +79 |
| ada-ha-events-tony | 5,820 | 5,822 | +2 |
| device-telemetry | 3,568 | 3,574 | +6 |
| kb-features | 131 | 145 | +14 |
| ada-ha-bank-personal-kk | 107 | 113 | +6 |
| kb-system | 15 | 20 | +5 |
| ada-ha-snapshots-michael | 39 | 41 | +2 |
| chaba-glossary | 2 | 3 | +1 |
| ada-cms-automation | 1 | 64 | +63 |

`ada-cms-pages` (35x) and `ada-cms-automation` (64x) are the clearest stale-vector cases: the advisor reports 1,468 and near-total summary coverage for CMS pages, so these vectors are fragment/summary rows attached to a handful of live documents. Treat `embedded_documents` as a vector-row count, not a document count.

### B.4 Failed and pending embeddings

`get_indexing_status` reports **74 failed** and **2 pending** embeddings against 1,371 completed (progress 99.85%, `indexed: false`, oldest pending 2026-11-30T10:54:10+07:00). The failure count is small relative to ~184k vectors but is a persistent tail: the review corpus includes a card named `mddb-vector-reindex-timeout-embed-failures`, indicating a known failure mode rather than a one-off. With no automations or webhooks (§ D), there is no in-system retry/escalation path; a bounded reindex sweep needs to be scheduled externally.

### B.5 Fragment vs document counting (important)

The advisor profiles expose a second, larger embedding population that `vector_stats` does not show as documents:

| Collection | vector_stats docs | advisor documents | advisor embedded fragments |
|---|---:|---:|---:|
| ada-ha-bank-devin-handoff | 154,698 | 154,699 | 158,821 |
| ada-ha-bank-devin-tony | 3,154 | 3,154 | 76,526 |
| ada-ha-events-michael | 801 | 803 | 2,242 |
| ada-ha-scenario-reports | 7,661 | 7,663 | 9,243 |
| ada-cms-pages | 15 | 15 | 1,468 |
| kb-operations | 291 | 291 | 822 |

`devin-tony` has **24 embedded fragments per document** (median document 3,388 words, 76% >500 words) and `events-michael` ~2.8 per document. This is passage data that should be enabling token savings — see § C.

---

## C. Search efficiency

### C.1 What the gain stats say

`get_gain(30d)` is unambiguous:

- **3,664 searches**, of which 3,626 vector, 36 fts, 1 hybrid, 1 cross.
- **Algorithms: flat 3,626, tfidf 36.** No HNSW/ANN index appears in any `search_advisor` profile (`builtIndexes: ["flat"]` for all 11 profiled collections). Fusion used once (`alpha`).
- **Tokens returned 14,119,184; tokens avoided 0; fragment hits 0; document hits 9,461; savedPercent 0.**

Interpretation: 99% of search volume is vector scan using the exact `flat` index, and **every result is a whole document**. Despite ~260k embedded fragments in the 11 profiled collections, passage-level retrieval never fires — hence zero token savings. The 14.12M tokens returned over 30 days is the cost the retrieval layer is failing to reduce.

Flat scan is the right choice for small collections (advisor confirms it for 9 of 11), but `devin-handoff` at ~159k vectors and `devin-tony` at ~76k fragments are the exceptions: the advisor recommends `sq` (int8 scalar quantization) for both.

### C.2 Search advisor results (11 largest + representative collections)

All profiles: 1024 dimensions, `semantic: true`, `builtIndexes: ["flat"]`, sampled 200–2,000 docs. Every recommendation is `hybrid` + `bm25`, `alpha` fusion, diversity weight 0.6.

| Collection | Docs (stats) | Embedded fragments | Median words | Search | FTS | Vector | Fusion | Retrieval mode | topK | Notable advice |
|---|---:|---:|---:|---|---|---|---|---|---:|---|
| ada-ha-bank-devin-handoff | 154,698 | 158,821 | 200 | hybrid | bm25 | **sq** | alpha 0.5 | parent | 10 | Quantize ~620 MiB vectors; diversity 0.6 |
| ada-ha-bank-devin-tony | 3,154 | 76,526 | 3,388 | hybrid | bm25 | **sq** | alpha **0.7** | **chunk** | 5 | 76% long docs; quote/semantic weighting; topK 5 |
| ada-ha-scenario-reports | 7,661 | 9,243 | 37 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | Leave summaryMode off (only 0.55% summaries) |
| ada-ha-events-tony | 5,820 | 6,249 | 4 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | bm25 length norm stops 4-word notes outranking answers |
| device-telemetry | 3,568 | 3,574 | 54 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | 54-word docs fit whole |
| ada-ha-events-michael | 801 | 2,242 | 204 | hybrid | bm25 | flat | alpha 0.5 | parent | 10 | Fragment-rich but still short enough for parent |
| yomi-digest | 487 | 502 | 13 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | 487 docs, 0 revisions (no history) |
| ada-ha-bank-general | 372 | 364 | 15 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | 15-word docs |
| kb-operations | 291 | 822 | 309 | hybrid | bm25 | flat | alpha **0.7** | parent | 10 | Long prose → semantic-weighted alpha |
| ada-cms-pages | 15 | 1,468 | 107 | hybrid | bm25 | flat | alpha 0.5 | parent | 10 | **summaryMode blend** — 93% of docs have summaries |
| host-logs-state | 15 | 15 | 21 | hybrid | bm25 | flat | alpha 0.5 | parent | 20 | Tiny collection, exact search |

`retrievalProfile` was emitted for all 11 collections (defaultSearchType, topK, retrievalMode, hybridStrategy, hybridAlpha, hybridAlphaSet; plus summaryMode for `ada-cms-pages`). **No collection config contains a `retrievalProfile`** — all 61 configs have only `type` and `maxRevisions` (plus the `chaba-lessons` evalSet). The advisor's advice is therefore entirely unapplied.

Note on `retrievalMode: parent`: for 9 of 11 collections the advisor finds documents short enough to return whole. Those collections will not generate token savings from chunk retrieval by design — the savings can only come from the long-form collections (`devin-tony` = chunk; `kb-operations`, `events-michael`, `devin-handoff` have 200+ median words) and from summary-aware retrieval on `ada-cms-pages`. The 0% gain is partly a workload property, not purely a misconfiguration — but **no measured gain at all** means the opportunity is currently unquantified.

### C.3 Metadata richness (source: `get_meta_keys`)

| Collection | Distinct meta keys | Richest keys (distinct values) | Comment |
|---|---:|---|---|
| ada-ha-bank-devin-handoff | 29 | subject 2,514 · job_id 2,395 · ts 2,987 · card 491 · session_id 68 | Excellent faceting potential; `status`, `source`, `kind`, `host`, `repo` available |
| ada-ha-scenario-reports | 65 | ts 6,010 · duration_s 780 · scenario 66 · suite 16 · status 6 | Very rich, well suited to hybrid/bm25 filtering |
| ada-ha-bank-devin-tony | 28 | attribute 3,122 · session_id 2,152 · source_keys 1,174 · session_name 576 | Rich but `attribute` is high-cardinality garbage-like IDs |
| ada-ha-events-tony | 19 | ts 5,374 · session_id 1,004 · period_start/end 36 · type 29 | Strong time/session facets |
| device-telemetry | 7 | ts 3,543 · device 10 · wan_ip 9 · city 5 | Sparse but adequate for telemetry |
| kb-operations / kb-features | 6 each | content_md5 + last_synced + rel_path + title (1 per doc) | Sync-managed; `content_md5` enables dedupe |
| yomi-digest | 10 | chat_id 65 · message_count 41 · date 22 | Adequate |

`host`, `status`, `source`, `written_by`, `ts`, `kind` recur across banks/events — enough structure to support filtered hybrid search instead of raw vector scan. This metadata is currently unused by the recorded searches (fusion used once in 30d).

---

## D. Operational

| Control | State | Consequence |
|---|---|---|
| Schemas | `[]` (0) | No `validate_document` enforcement; any shape accepted into any collection |
| Automations | `rules: []`, total 0 | No in-DB triggers/cron for retention, reindex, or alerts |
| Webhooks | `[]` | No change notification path |
| Curation rules | `rules: []`, total 0 | No pinning/boost/demotion; ranking is purely algorithmic |
| Geo | ready but `collections: {}` | No geo index cost; also no geo capability in use |
| Retention | `maxRevisions` configured 10/20/50 on 61 collections | Not reflected in stored data: 19 collections >3x, up to 173,030 revisions |
| Prune | Not exposed via MDDB read tools | Prior review `mddb-storage-review-2026-11-24.md` found `prune-old-docs.timer` enabled while `host-logs: list failed — timed out` was swallowed and the service exited 0; now patched to exit non-zero, with no `OnFailure` target decision yet |
| Backup | Not exposed via MDDB read tools | Prior review found a 2026-11-24 incident: native backup produced no file, filecopy fallback hit ENOSPC and left an unverified 70 GiB copy, a truncated 844 MB CMS "backup" had to be replaced, and the hardened script had never been deployed. Remediated the same day: hardened script deployed, fresh verified CMS backup taken, verified ops snapshot held at idc02 and in tony-dell restic (`0a2cd4d8`, tag `mddb-ops-20261124`), re-verified 2026-11-26. The offline compact was scheduled 2026-11-29 05:00 +07 — **its outcome is outside the data available to this report and should be confirmed separately** |

---

## E. Collection hygiene

- **9 scratch/dev/test collections**: `ada-cms-pages-kk-dev`, `ada-ha-bank-dev-scratch`, `ada-ha-events-dev`, `ada-ha-events-dev-scratch`, `ada-ha-events-kk-dev`, `ada-ha-recall-summary-dev`, `ada-ha-recall-summary-kk-dev`, `scratch-replication-probe`, `test`. Combined: ~483 docs, ~513 revisions. `ada-ha-events-dev` (417 docs) is large enough to be a real workload masquerading as a dev collection.
- **Personal copies by owner**: `ada-ha-bank-personal-{tony,kk,michael,nhong,testo}`, `ada-ha-bank-{ideas,note,projects}-tony`, `ada-ha-bank-developer-tony`, `ada-ha-device-{confidence,safety}-tony`, `ada-ha-recall-summary-{tony,kk,kk-dev,dev,michael,shared}`, plus event/snapshot banks per person (`ada`, `michael`, `tony`, `kk`). Many are tiny (1–39 docs) and duplicate each other's schema/purpose.
- **No revisions but live docs** (5): `yomi-digest` (487 docs, 0 revisions), `ada-ha-device-confidence-tony` (2), `ada-ha-device-safety-tony` (2), `ops-digests` (1), `ssot` (1, also 0 embeddings). Likely append-only/derived collections — intentional for digests, but they should be marked as such so retention policy does not treat them as broken history.
- **Stale config**: `host-logs` has a config (`maxRevisions: 20`) but no collection in `get_stats`; only `host-logs-state` exists. Conversely `chaba-architecture`, `chaba-archive`, `chaba-docs` are empty collections with no config at all — the three empties with orphan embeddings.
- **Config drift**: 3 collections configured at `maxRevisions: 20` or `50` (`ada-cms-pages` 50, `devin-tony` 20, `events-tony` 20, `events-michael` 20, `scenario-reports` 20, `yomi-digest` 20, plus others) while most sit at 10 — no per-collection rationale is recorded in the configs.

---

## Prioritized recommendations

Impact: H = high, M = medium, L = low. Effort: S = <1h, M = a few hours, L = needs maintenance window/approval.

| # | Recommendation | Impact | Effort | Detail / measured basis |
|---|---|---|---|---|
| 1 | **Turn on measured passage retrieval for long-form collections.** Apply `retrievalProfile` `retrievalMode: chunk`, `topK: 5` to `ada-ha-bank-devin-tony` and evaluate `chunk`/summary modes on `devin-handoff`, `kb-operations`, `events-michael`, `ada-cms-pages`; verify with `run_eval` using the existing `chaba-lessons` evalSet as the pattern. | **H** | M | 14.12M tokens returned / 0 avoided / 0 fragment hits in 30d; `devin-tony` has 76,526 fragments at 3,388 median words per doc. Expect the first non-zero `tokensAvoided` and a measurable saved% rather than a guessed figure. |
| 2 | **Apply the advisor `retrievalProfile` and algorithms to all 11 profiled collections.** hybrid + bm25 + alpha (0.5 or 0.7), topK 10/20/5, diversity 0.6; `sq` for the two large vector sets; `summaryMode: blend` for `ada-cms-pages`. | **H** | M | All 11 currently `flat`; 3,626 flat searches in 30d. `sq` cuts the ~620 MiB + ~299 MiB vector footprint with effectively no recall loss per advisor. Fusion used once — hybrid is not being exercised. |
| 3 | **Retire the 7 orphaned-embedding collections / rebuild their indexes** (start with `infrastructure-ssot` 2,996 vectors, `documents` 274). Drop the 4 truly empty collections or re-import documents if they are still wanted. | **H** | M | 3,317 vectors with 0 documents; ~1.8% of all embedded rows. Frees index space and stops these collections appearing in search results as dead vectors. Requires explicit keep/drop decision per collection — do not auto-delete. |
| 4 | **Repair the 10 under-embedded collections and drain the 74 failed / 2 pending embedding jobs** with a bounded reindex sweep. | **M** | M | `bank-github` 15/79 missing (19%), `bank-general` 11/372, `bank-purchase` 13/49, `personal-tony` 13/239. Failures are documented as a known timeout mode; add a failure alert, not just a retry. |
| 5 | **Enforce retention against the 19 >3x collections** and reconcile config (`maxRevisions` 10–20) with actual stored history. | **H** | L | 173,030 revisions in `devin-handoff`, 17,932 in `devin-tony`. Stop growth first (config/retention gate), then plan an offline compact with a verified backup; use the 2026-11-24 runbook gates (restore point, ≥60 GiB free, low-load window, rollback file) unchanged. |
| 6 | **Audit the bbolt freelist offline and compact this instance if free pages are a large fraction.** | **M** | L | 18.47 GiB file with heavy revision churn; prior review found ~85% free pages on the ops instance. Do **not** assume that ratio here — measure it. Schedule under the same downtime/approval process; confirm the outcome of the 2026-11-29 ops compact first. |
| 7 | **Add in-DB guardrails:** at least one schema for the high-value `bank-*` and `events-*` collections, and automations/webhooks for embed-failure alerts and prune-result notification. | **M** | M | 0 schemas / 0 automations / 0 webhooks / 0 curation rules. The prior review showed an enabled timer could swallow a timeout and exit 0 for multiple cycles — an in-system alert closes that blind spot. |
| 8 | **Normalize collection hygiene:** merge or archive dead personal/dev copies, mark derived collections as append-only, remove the stale `host-logs` config, and give the 3 unconfigured empty collections an explicit keep/drop decision. | **L** | S–M | 9 scratch/dev/test collections, ~10 small personal banks, 5 no-history collections, 1 stale config. Low storage payoff, high clarity payoff. |
| 9 | **Use existing metadata for filtered hybrid search** instead of raw vector scan (`status`, `host`, `source`, `kind`, `ts`, `rel_path`, `content_md5`). | **M** | M | 29 keys in `devin-handoff`, 65 in `scenario-reports`, 19 in `events-tony`; fusion used once in 30d. Filtering reduces the candidate set before the vector scan. |

### Quick wins (no data deletion, no downtime)

1. Copy the advisor `retrievalProfile` blocks into collection configs for the 11 profiled collections — especially `retrievalMode: chunk` / `topK: 5` for `ada-ha-bank-devin-tony` and `summaryMode: blend` for `ada-cms-pages`. Pure config write, immediately measurable via `get_gain`.
2. Establish a **gain baseline after the change** (7d then 30d) so the 0% figure becomes a tracked KPI: `tokensAvoided`, `fragmentHits`, `savedPercent`, and searches by algorithm.
3. Add a failure alert for the 74 failed embeddings — today they are visible only by polling `get_indexing_status`.
4. Remove the stale `host-logs` config and document the intended keep/drop decision for `chaba-architecture`, `chaba-archive`, `chaba-docs`.
5. Re-run `search_advisor` after any config change; the advisor is cheap and gives an independent check that the profile is still appropriate.

---

## Data sources and method

All live data came from read-only MDDB tools on 2026-11-30:

`get_stats`, `vector_stats`, `get_indexing_status`, `get_gain` (window `30d`), `list_collection_configs`, `get_collection_config`, `list_schemas`, `list_automation`, `list_webhooks`, `geo_stats`, `list_curation_rules`, `search_advisor` (11 collections), `get_meta_keys` (8 collections). No write, delete, reindex, compact, config-set or backup tool was invoked.

Prior-review citations (local, read-only):

- `/home/tony/tony-projects/infra/mddb-storage-review-2026-11-24.md` — freelist shape, prune timeout swallowed, backup incident, two verified restore points, compact runbook and 2026-11-29 schedule (all for the **mddb-ops** instance).
- `/home/tony/tony-projects/infra/mddb-storage-benchmark-2026-11-24.md` — fleet storage baseline, 50 GiB review heuristic, `mddb-cms` backup-generation drift.

Derived figures (ratios, deltas, sums, percentages) were computed from the returned values; `embedded_documents` is treated as a vector-row count, which is why "over-embedded" entries appear for fragment-rich collections. Where `search_advisor` and `vector_stats` disagree on embedded counts, both are shown and the difference is attributed to fragment/summary vectors. Nothing in this report should be read as a measurement of the current instance's bbolt freelist or backup freshness — those require host-level checks outside the read-only MDDB tool set.
