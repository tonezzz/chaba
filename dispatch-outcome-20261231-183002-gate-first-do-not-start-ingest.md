# Dispatch Outcome — `weaviate-cms-pages-bench-arm-mddb-export` (2026-12-31)

## What changed / was found

1. **Gate verification (passed):**
   - `weaviate-ssotdocument-corpus-expansion-i-72f11d` (KNB-3664) is `column: done` / `action.status: done` (closed 2026-12-30 14:17).
   - `SSOTDocument` Aggregate count on `http://100.123.163.11:8084` verified stable at `177,453` across two polls, with no `index-ssot` process running.

2. **Step 1 — MDDB export (`data/cms-pages-export.jsonl`, gitignored):**
   - Exported all 4 collections from `http://100.102.134.91:11027/v1/search` (`limit: 500`, paginated by `offset`):
     - `ada-cms-pages`: 2,110 docs (1,987 `en`, 123 `th`)
     - `ada-cms-pages-kk`: 168 docs (108 `en`, 60 `th`)
     - `ada-cms-pages-kk-dev`: 19 docs (`en`)
     - `ada-cms-pages-mn`: 10 docs (`en`)
     - **Total:** 2,307 docs → 13,087 Chonkie chunks (`512` tokens / `50` overlap).

3. **Step 2 & 3 — `CMSPage` schema & ingest (`scripts/weaviate/cms-schema.json`, `scripts/weaviate/index-cms-pages.py`):**
   - Created Weaviate class `CMSPage` on `http://100.123.163.11:8084` (`vectorizer: "none"`, HNSW cosine, 384d; properties: `title`, `content`, `path`, `key`, `collection`, `bank`, `lang`, `status`, `kind`, `updated`, `chunkIndex`, `totalChunks`).
   - Verified deterministic UUID (`uuid5(NAMESPACE_URL, "CMSPage|collection|key|lang|chunkIndex")`) idempotent upsert on 2 docs (15 chunks → re-run remained 15 chunks).
   - Verified `all-MiniLM-L6-v2` local CPU equivalence against `http://100.123.163.11:5000/embed-single` (`cosine = 0.9999999999998566`, `max diff = 8.94e-08`), and added `--local-embed` + `--doc-slice` + `--resume-from-weaviate`.
   - Partial ingest reached **11,099 / 13,087 chunks** before stopping cleanly ahead of the 30-minute dispatch timeout (`--print-timeout 30m`) while Ollama `llama-server` held ~480% CPU on `tony-omen`. Remaining ~1,988 chunks can be completed in ~2–3 minutes via `--local-embed --resume-from-weaviate` (no re-embedding of already-upserted chunks).

4. **Step 4 — Bench fixture & runner (`fixtures/bench-retrieval-mddb-weaviate.json`, `scripts/bench-retrieval-mddb-weaviate.py`):**
   - Kept all 50 `shared` + 12 existing `cms` queries and added 6 `kk`/`mn` `cms` queries (`c13`–`c18`: 3 Thai in `ada-cms-pages-kk`, 1 English in `ada-cms-pages-kk`, 1 English in `ada-cms-pages-kk-dev`, 1 English in `ada-cms-pages-mn`).
   - Extended `scripts/bench-retrieval-mddb-weaviate.py` with `weaviate-cms` arm (`CMSPage` hybrid `alpha=0.5`, `:5000/embed-single`, doc-level dedupe to `(collection,key,lang)`), `mddb-cms` arm across all 4 `ada-cms-pages*` collections deduped to `(collection,key,lang)`, per-lang CMS splits, and `--subset` / `--out-md` flags.
   - Smoke-tested `python3 scripts/bench-retrieval-mddb-weaviate.py --subset cms --limit 2 --no-publish`: `c01` (`mddb hit=False 15380.6ms | wv hit=True rank=1 1338.7ms`), `c02` (`mddb hit=True rank=1 5471.9ms | wv hit=True rank=1 1823.7ms`).

## How to verify & finish remainder

1. Complete the remaining ~2,020 chunks in `CMSPage`:
   ```bash
   /home/tony/venv-embeddings/bin/python scripts/weaviate/index-cms-pages.py --refresh-export --local-embed --resume-from-weaviate --batch-size 128
   ```
   Verify `Aggregate { CMSPage { meta { count } } }` == `13087`.
2. Run the bench (`cms` + `shared`) and generate reports:
   ```bash
   python3 scripts/bench-retrieval-inventory.py
   python3 scripts/bench-retrieval-mddb-weaviate.py --out docs/reports/bench-retrieval-cms-pages-2026-12-31.json --out-md docs/reports/bench-retrieval-cms-pages-2026-12-31.md
   ```
3. Write `docs/ssot/jobs/mddb/2026-12-31-weaviate-cms-pages-bench-arm.yml`, post the a/b verdict + numbers to card comms, and enforce option (a) sync-job card vs option (b) `DELETE /v1/schema/CMSPage`.

```yaml
spec_coverage:
  - item: "GATE FIRST: verify KNB-3664 closed and SSOTDocument Aggregate count stable"
    status: done
    note: "weaviate-ssotdocument-corpus-expansion-i-72f11d closed done; SSOTDocument Aggregate stable at 177,453"
  - item: "Step 1: Export all 4 ada-cms-pages* collections from :11027 into data/cms-pages-export.jsonl"
    status: done
    note: "Exported 2,307 docs (2110 + 168 + 19 + 10) into data/cms-pages-export.jsonl"
  - item: "Step 2: Create Weaviate class CMSPage on :8084 mirroring SSOTDocument (384d, vectorizer:none)"
    status: done
    note: "scripts/weaviate/cms-schema.json committed and CMSPage created on :8084"
  - item: "Step 3: Chunk 512/50, embed MiniLM, idempotent upsert per (collection|key|lang|chunkIndex)"
    status: partial
    note: "scripts/weaviate/index-cms-pages.py built and idempotency verified; 11,099/13,087 chunks ingested before 30m timeout boundary (~1,988 chunks remain via --resume-from-weaviate)"
  - item: "Step 4: Extend fixtures/bench-retrieval-mddb-weaviate.json (+kk/mn queries) and bench script with weaviate-cms arm"
    status: done
    note: "Added c13-c18 (kk/kk-dev/mn en+th), added weaviate-cms + mddb-cms (collection,key,lang) dedupe, smoke-tested 2 queries"
  - item: "Step 5 & DECISION RULE: Run full bench, write docs/reports/bench-retrieval-cms-pages-<date>.md+.json and docs/ssot/jobs/ doc, enforce a/b verdict"
    status: not-done
    note: "Blocked on finishing the final ~2,020 CMSPage chunks (~2-3 min) so bench runs against the complete 13,087-chunk corpus"

lessons:
  - "HTTP /embed-single on idc02 :5000 takes ~1.8s/req (~0.5-1.0s/chunk even batched) so 13k chunks cannot complete inside a 30m agy-dispatch timeout; local all-MiniLM-L6-v2 matches idc02 :5000 at cosine 0.9999999999998566 and runs ~10x faster."
  - "Chonkie SentenceChunker(512,50) produced 13,087 chunks across the 2,307 CMS docs (avg ~412 chars/chunk); --resume-from-weaviate querying (path, chunkIndex) avoids re-embedding across split runs."
  - "ada-cms-pages-kk-dev contains 3 near-duplicate watering-schedule test pages; pick distinct pages (e.g. trip-capetown-qc) for unambiguous known-item qrels."
  - "bench-retrieval-inventory.py can hit transient HTTP 503 on :11027/v1/search with tight limit=100 pagination; retry/backoff on 503 is needed."
```
