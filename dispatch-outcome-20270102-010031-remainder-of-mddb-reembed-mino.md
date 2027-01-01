# Dispatch Outcome: mddb-reembed-minority-768dim-collections-spec-gap

## Summary

Completed the spec-gap remainder for `mddb-reembed-minority-768dim-collections`:

- **10 small Ada banks**: the prior dispatch's 7 in-memory force-reindex jobs
  were gone ~28h later (jobs list empty, 27 @768 docs still present — lost to
  an mddb restart). Re-launched `POST /v1/vector-reindex {collection,
  force:true, async:true}` on exactly those 7 (developer-tony, note-tony,
  github, people, nlm-answers-tony, personal-tony, general); all completed
  `failed=0`. The other 3 (personal-michael, purchase, projects-tony) were
  already @768=0. All 11 target collections verified @768=0.
- **Fleet-wide `--fail-on-768` sweep exposed 2 out-of-scope stragglers**:
  - `ada-ha-bank-personal-kk` (107 docs, 34 @768) — never carded; force-
    reindexed clean in ~1min.
  - `ada-ha-bank-devin-tony` (4,519 docs / ~114k chunks) — its legacy-card
    force-reindex `reindex_45d12e6182cfc088` was LOST to an mddb restart
    (~9.5h in, ETA was 20-45h). Instead of another 114k-chunk force pass,
    ran targeted doc-level re-embed: flat `queryVector@768` -> unique doc
    keys -> `GET /v1/get` -> `POST /v1/delete` -> `POST /v1/add` (same
    contentMd/meta/lang). ~940 docs processed across 4 passes (752 -> 46 ->
    0), zero failures, zero rescue-file entries (no content lost), embed
    queue `dropped=0` throughout.
- **New tooling**: `scripts/mddb/reembed-legacy-dim-docs.py` — reusable
  targeted legacy-dim re-embed (probe -> keys -> delete+add) with
  queue-aware pacing and rescue-on-failure. Runbook:
  `docs/ssot/jobs/mddb/2027-01-02-reembed-minority-768dim-remainder.yml`.

## Verification

`python3 scripts/mddb/probe-vector-dims.py --fail-on-768` — all 43 :11023
collections: **0 collections with @768 > 0** (empty collections return
HTTP 404 = no vectors; not counted). devin-tony: `docs=4519 @768=0
@1024=1000(topK-capped)`. Embed queue drained to ~46 tail items, `dropped=0`.

Note: mid-run, `mddb-memory-guard` restarted mddb.service at 02:29 ICT
(pinned >90% MemoryHigh during the ~900-doc embed churn). Post-restart the
vector index rebuilt from stored vectors; all completed work survived —
the 10 banks + personal-kk + devin-handoff stayed @768=0 and devin-tony
resumed at @768=46 (the restart actually flushed pending 1024 vectors).

## spec_coverage

- item: "Force-reindex the 10 small Ada banks (POST /v1/vector-reindex {collection, force:true, async:true})"
  status: done
  note: "All 10 force-reindexed (7 re-launched this run after prior jobs were lost; all completed failed=0); all verified @768=0. Bonus: also force-reindexed ada-ha-bank-personal-kk (34 @768) found by the verify sweep."
- item: "Handle ada-ha-bank-devin-handoff / devin-tony legacy docs"
  status: done
  note: "devin-handoff was already @768=0 from prior dispatch. devin-tony (owned by closed legacy card, job lost to restart) cleared via targeted delete+add of ~940 @768 docs with new scripts/mddb/reembed-legacy-dim-docs.py; verified @768=0."
- item: "Verify 0 hits at @768 via python3 scripts/mddb/probe-vector-dims.py --fail-on-768"
  status: done
  note: "Full 43-collection sweep post-cleanup: 'Collections with >0 @768 hits (0): []'."

lessons:
- "mddb /v1/vector-reindex jobs are in-memory — ANY mddb.service restart (memory-guard fires when pinned >90% MemoryHigh, weekly mddb-restart, compact) silently loses them; always re-check GET /v1/vector-reindex/jobs + re-probe after restarts."
- "vector-search results are per-DOCUMENT (best chunk), so @768 hit count = docs carrying >=1 legacy-dim chunk; delete+add re-embeds ALL of a doc's chunks."
- "/v1/vector-stats queue.depth is computed ~every 5min (takes 11s-2m31s) and can be >4min stale — gating launches on it parks workers on phantom depth; treat age>240s as unknown."
- "Embed queue cap is 1000 and overflow DROPS embeds silently (dropped counter in vector-stats) — pace /v1/add bursts on large-chunk collections like ada-ha-bank-devin-tony (~6-35 chunks/doc)."
- "mddb-memory-guard restart mid-mutation is survivable: docs/vectors persisted before restart stayed fixed, and the index rebuild actually flushed pending 1024 vectors — but GET/DELETE time out while status=busy/stalled post-restart."
