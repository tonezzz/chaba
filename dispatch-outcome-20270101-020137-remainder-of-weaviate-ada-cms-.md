# Dispatch outcome — weaviate-ada-cms-pages-coverage-dual-sto-5c5a49 spec-gap gen=2

Date: 2027-01-01 · host: tony-macbook · card: weaviate-ada-cms-pages-coverage-dual-sto-5c5-spec-gap-474bbd
Branch: `dispatch/20270101-020137-remainder-of-weaviate-ada-cms-` · commit `d9dbf673a76`

## What this dispatch did

The single uncovered item — "After KNB-3664 ships, extend
fixtures/bench-retrieval with a cms-pages weaviate arm → bench → build
sync job (a) or close (b)" — was live work, not stale: KNB-3664 is done,
the fixture/bench-script arm was already merged (MEM-3691, commit
`addcdbc3426`), but the CMSPage ingest sat at 11,099/13,087 chunks and
the dedicated remainder card (`weaviate-cms-pages-bench-arm-mddb-export-spec-gap`)
was still queued. Rather than declare not-done again (which would spawn
gen-3), this dispatch completed the work end-to-end:

1. **Re-exported** all 4 `ada-cms-pages*` mddb collections
   (`data/cms-pages-export.jsonl`, gitignored): 2,309 docs
   (2,112 + 168 + 19 + 10 — corpus grew +2 since MEM-3691).
2. **Chunker parity**: chonkie **1.7.0** reproduces the stored weaviate
   chunks exactly (4 complete docs, 24 chunks, 0 mismatches);
   chonkie 2.0.0 produces different boundaries — pinned 1.7.0.
3. **Embed parity**: local all-MiniLM-L6-v2 == :5000/embed-single at
   cosine ~1.0. Remote `/embed` batch (64×~512tok) exceeded 170s on CPU,
   so ingest ran `--local-embed` (~23 chunks/s incl. chunking).
4. **Ingest completed**: `CMSPage` Aggregate = **13,241** chunks
   (832 docs processed, 1,477 idempotent skips, 8,492 upserted, 6.2 min).
5. **Bench ran**: `scripts/bench-retrieval-mddb-weaviate.py --no-publish`
   on `fixtures/bench-retrieval-mddb-weaviate.json`, 68 queries
   (50 shared + 18 cms) → `docs/reports/bench-retrieval-cms-pages-2027-01-01.{md,json}`.
6. **Verdict enforced — OPTION (a)**: weaviate-cms recall@5 **0.9444** /
   MRR **0.8302** vs mddb-cms **0.6667** / **0.5296** (n=18; th subset
   1.0 vs 0.5). Per the pre-registered rule → recurring sync job filed:
   **`weaviate-cms-pages-sync-job-timer` (MEM-3902, queued)** with
   job-card install-evidence done-when (timer on tony_omen + first-run rc=0).
7. **Trail**: job doc `docs/ssot/jobs/mddb/2027-01-01-weaviate-cms-pages-bench-arm.yml`;
   decision doc `2026-12-30-weaviate-cms-pages-dual-store-decision.yml`
   followups updated with the verdict.

## Notable findings / fixes

- **False verdict artifact**: `docs/reports/bench-retrieval-weaviate-corpus-v2-2027-01-01.md`
  (merged by the qrel-staleness dispatch) carries an auto-generated
  "OPTION (b) … delete CMSPage" line — the v2 fixture has zero cms
  queries so the rule was never evaluable, but the script defaulted to
  (b). Patched `scripts/bench-retrieval-mddb-weaviate.py` to print
  "NO VERDICT — cms subset empty" when either cms arm scores n=0, and
  posted a warning comment on `bench-v2-recurring-event-qrel-staleness`.
  CMSPage was NOT deleted.
- **Weaviate GraphQL pagination caps offset+limit ≤ 10,000** —
  `fetch_existing_doc_chunks` in `index-cms-pages.py` silently misses
  the tail ~1–2k chunks, so every resume run re-upserts them
  (idempotent, ~2k redundant embeds). Documented as a known gap on
  MEM-3902.
- **Upsert-only sync caveat**: docs deleted from mddb or shrinking in
  chunk count leave stale CMSPage chunks — flagged for the sync job's
  reconcile pass on MEM-3902.
- Comms posted: this card (progress), `weaviate-cms-pages-bench-arm-mddb-export-spec-gap`
  (superseded — both its uncovered items now done), and the v2-bench card (false-verdict warning).

## spec_coverage

spec_coverage:
  - item: "After KNB-3664 ships, extend fixtures/bench-retrieval with a cms-pages weaviate arm → bench → build sync job (a) or close (b)"
    status: done
    note: "Arm extension was already merged (MEM-3691). This dispatch finished the CMSPage ingest (13,241 chunks), ran the full 68-query bench (docs/reports/bench-retrieval-cms-pages-2027-01-01.{md,json}), and enforced the pre-registered verdict: OPTION (a) — sync job filed as weaviate-cms-pages-sync-job-timer (MEM-3902, queued, install-evidence done-when). Job doc docs/ssot/jobs/mddb/2027-01-01-weaviate-cms-pages-bench-arm.yml; decision doc updated."

## How to verify

- `curl http://100.123.163.11:8084/v1/graphql -d '{"query":"{Aggregate{CMSPage{meta{count}}}}"}'` → 13241
- `docs/reports/bench-retrieval-cms-pages-2027-01-01.md` — cms subset table: weaviate-cms 0.9444/0.8302 vs mddb 0.6667/0.5296, verdict OPTION (a)
- `git show d9dbf673a76` — report, job doc, decision-doc followup, verdict-guard patch
- Board: MEM-3902 `weaviate-cms-pages-sync-job-timer` queued; MEM-3691 spec-gap card commented superseded

lessons:
  - "Chunker version is part of ingest identity: chonkie 2.0.0 vs 1.7.0 produce different SentenceChunker(512,50) boundaries — verify parity against stored chunks before bulk re-ingest, and pin the version (venv-embeddings on tony-omen = 1.7.0)."
  - "Weaviate GraphQL offset+limit silently caps at 10,000 results — pagination helpers that don't notice return truncated inventories (fetch_existing_doc_chunks missed the CMSPage tail; same cap hit weaviate-docs.json inventory at ~10k of 177k SSOTDocument objects)."
  - "Remote :5000/embed (CPU all-MiniLM-L6-v2) takes >170s for a 64×512-token batch — fine for bench queries, unusable for bulk ingest; --local-embed with sentence-transformers matches it at cosine ~1.0 and runs ~23 chunks/s end-to-end."
  - "Auto-generated bench verdicts must gate on n>0: an empty subset silently produced a false 'OPTION (b) delete CMSPage' verdict in a merged report — check denominators before enforcing decision rules."
  - "Spec-gap gen-N chains: when the uncovered item's dedicated remainder card is still queued and the work is bounded, completing it directly breaks the chain — re-declaring not-done just mints gen-N+1."
