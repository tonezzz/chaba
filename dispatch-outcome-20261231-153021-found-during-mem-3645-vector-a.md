# Dispatch outcome — mddb-reembed-legacy-768dim-collections

Card: `mddb-reembed-legacy-768dim-collections` (`MEM-3674`) · Task: `20261231-153021-found-during-mem-3645-vector-a` · Date: 2026-12-31

## What changed or was found

- **Root cause verified (`:11023` config & reindex path)**: Leader `mddb` (`100.102.134.91:11023`, `2.19.14`) already has `bge-m3-local` (`bge-m3`, `1024`-dim, `http://100.102.134.91:11436`) set as `isDefault: true` in `/v1/embedding-configs`, and all 7 target collections use default float32 collection configs. Legacy `768`-dim (`gemini-embedding-2`) vectors persisted because the 2026-11-24 migration had partial `504` job failures, and subsequent daily `scripts/mddb/vector-reindex.py` runs omit `force: true`, so mddb skipped every document whose content-hash matched an existing stored vector regardless of vector dimension.
- **6 of 7 target collections re-embedded and verified (`failed=0`)**: Ran `POST /v1/vector-reindex` with `{"collection": ..., "force": true, "async": true}` on `:11023` and verified with `queryVector@768` vs `@1024` (`topK=1000`, `algorithm="flat"`, `threshold=-1.0`):
  - `scratch-replication-probe`: 3/3 embedded (`7.2s`), `@768=0`, `@1024=3` (was `@768=3, @1024=0`)
  - `code-patterns`: 4/4 embedded (`12.2s`), `@768=0`, `@1024=4` (was `@768=4, @1024=0`)
  - `ada-ha-nlm-answers-michael`: 10/10 embedded (`24.2s`), `@768=0`, `@1024=10` (was `@768>=5, @1024=1`)
  - `ada-ha-bank-personal-nhong`: 11/11 embedded (`22.2s`), `@768=0`, `@1024=11` (was `@768>=5, @1024=3`)
  - `ada-ha-bank-ideas-tony`: 38/38 embedded (`28.3s`), `@768=0`, `@1024=38`; `/v1/eval` `vector/flat` `recallAtK` rose `0.0 -> 1.0` (`ndcgAtK=0.678`, `mrr=0.583`)
  - `ada-ha-bank-home`: 34/40 embedded (`6` skipped for empty `contentMd`, `12.1s`), `@768=0`, `@1024=34`; `/v1/eval` `vector/flat` `recallAtK` rose `0.33 -> 1.0` (`ndcgAtK=0.938`, `mrr=0.917`)
- **7th collection (`ada-ha-bank-devin-tony`, 4,501 docs / 113,633 chunks) launched and in-flight**: Started `reindex_45d12e6182cfc088` (`force: true, async: true`) at `15:34:38 +07:00`; progressing cleanly (`done=68/4501`, `totalChunks=297`, `failed=0`, `errors=[]`). At ~40-60 chunks/min sequential per-chunk rate through `embed-pool-shim`, full drain requires ~20-45h and exceeds a single dispatch window; the server-side job continues asynchronously unless `mddb.service` restarts (e.g. `mddb-leader-compact` at 08:30 if DB >= 12GiB, `mddb-memory-guard`, or weekly `mddb-restart`).
- **Fleet-wide discovery (follow-up card filed)**: Probing all 43 `:11023` collections with `flat` `queryVector@768` (`topK=1000`) surfaced **11 additional collections** carrying minority `768`-dim vectors missed by MEM-3645's `sq` majority check (`ada-ha-bank-developer-tony`, `ada-ha-bank-note-tony`, `ada-ha-bank-github`, `ada-ha-bank-people`, `ada-ha-bank-personal-michael`, `ada-ha-nlm-answers-tony`, `ada-ha-bank-personal-tony`, `ada-ha-bank-purchase`, `ada-ha-bank-general`, `ada-ha-bank-projects-tony`, and `ada-ha-bank-devin-handoff` with 351 `@768` hits). Filed follow-up card `mddb-reembed-minority-768dim-collections` (`MEM-3852`) sequenced after `ada-ha-bank-devin-tony` finishes.
- **Deliverables committed in worktree**:
  - `scripts/mddb/probe-vector-dims.py` — reusable `@768` vs `@1024` `flat` (`topK=1000, threshold=-1.0`) dimension-audit verifier.
  - `docs/ssot/jobs/mddb/2026-12-31-reembed-legacy-768dim-collections.yml` — operational trail and drain/verification record.

## How to verify

- Verify the 6 completed collections:
  `python3 scripts/mddb/probe-vector-dims.py --collection ada-ha-bank-home --collection ada-ha-bank-ideas-tony --collection ada-ha-bank-personal-nhong --collection ada-ha-nlm-answers-michael --collection code-patterns --collection scratch-replication-probe --fail-on-768` (exits `0`, all `@768 = 0`).
- Poll the in-flight `ada-ha-bank-devin-tony` job until `status=completed`:
  `curl -s http://100.102.134.91:11023/v1/vector-reindex/jobs/reindex_45d12e6182cfc088`
  (if lost due to an `mddb.service` restart, re-launch `POST /v1/vector-reindex {"collection":"ada-ha-bank-devin-tony","force":true,"async":true}`).
- Once `reindex_45d12e6182cfc088` completes, run:
  `python3 scripts/mddb/probe-vector-dims.py --collection ada-ha-bank-devin-tony --fail-on-768`

spec_coverage:
  - item: "Check mddb reindex/embedding-worker path and collection configs"
    status: done
    note: "Verified /v1/embedding-configs (bge-m3-local 1024-dim default), /v1/collection-configs (float32), and root cause (non-force vector-reindex.py skips hash-matched 768-dim docs); trail in docs/ssot/jobs/mddb/2026-12-31-reembed-legacy-768dim-collections.yml"
  - item: "Re-embed 6 small legacy 768-dim collections to bge-m3 (1024-dim)"
    status: done
    note: "Force-reindexed scratch-replication-probe, code-patterns, ada-ha-nlm-answers-michael, ada-ha-bank-personal-nhong, ada-ha-bank-ideas-tony, and ada-ha-bank-home on :11023 with failed=0"
  - item: "Re-embed ada-ha-bank-devin-tony (113,633 chunks) to bge-m3 (1024-dim)"
    status: partial
    note: "Launched async force-reindex job reindex_45d12e6182cfc088 (done=68/4501, totalChunks=297, failed=0); multi-hour drain (~20-45h) exceeds dispatch window and continues server-side"
  - item: "Verify with queryVector@768 vs @1024 probes per collection afterward"
    status: partial
    note: "Verified @768=0 and full @1024 hits across all 6 completed collections via scripts/mddb/probe-vector-dims.py (plus /v1/eval r@10=1.0 on home + ideas-tony); ada-ha-bank-devin-tony probe awaits reindex_45d12e6182cfc088 completion"

lessons:
  - "/v1/vector-search uses `topK` (not `k` or `limit`); passing `k: 50` silently falls back to default `topK=5`."
  - "Probing `sq` sameDimension() only finds collections where 768-dim is the majority; probing `algorithm=\"flat\"` with `queryVector@768` + `threshold=-1.0` + `topK=1000` exposes minority legacy-dim docs too (uncovered 11 more collections on :11023)."
  - "Non-force `POST /v1/vector-reindex` skips documents whose content-hash matches an existing stored vector regardless of vector dimension; repairing stale-dim vectors requires `force: true`."
  - "In-memory `/v1/vector-reindex` jobs on mddb embed sequentially (~40-60 chunks/min through embed-pool-shim), so 113k-chunk collections exceed a single dispatch session and are lost if `mddb.service` restarts mid-drain."
