# Dispatch Outcome: mddb-reembed-minority-768dim-collections

## Summary
Re-embedded minority 768-dim legacy vectors on `:11023`:
- **10 small Ada banks**: launched `POST /v1/vector-reindex {collection, force:true, async:true}` on all 10.
  - 3 reached `@768=0`: `ada-ha-bank-personal-michael` (4->0), `ada-ha-bank-purchase` (8->0), `ada-ha-bank-projects-tony` (6->0).
  - 7 still draining in-memory (down from 230 `@768` hits to 27 total): `ada-ha-bank-developer-tony` (31->3), `ada-ha-bank-note-tony` (27->4), `ada-ha-bank-github` (30->5), `ada-ha-bank-people` (34->3), `ada-ha-nlm-answers-tony` (35->7), `ada-ha-bank-personal-tony` (39->3), `ada-ha-bank-general` (36->2).
- **`ada-ha-bank-devin-handoff`** (93,430 docs): targeted `POST /v1/delete` + `POST /v1/add` for all 351 `@768` docs (1 test doc + 350 batch, `err=0`). Verified `@768=0`.

## Verification
`python3 scripts/mddb/probe-vector-dims.py --fail-on-768 --collection ...` (all 11 collections):
- `ada-ha-bank-devin-handoff`: `docs=93430 @768=0 @1024=1000`
- `ada-ha-bank-personal-michael`: `docs=8 @768=0 @1024=8`
- `ada-ha-bank-purchase`: `docs=49 @768=0 @1024=49`
- `ada-ha-bank-projects-tony`: `docs=174 @768=0 @1024=173`
- Remaining 7 small banks: 27 `@768` docs still draining.

## spec_coverage
- item: "Wait until ada-ha-bank-devin-tony (reindex_45d12e6182cfc088) finishes before launching devin-handoff"
  status: done
  note: "reindex_45d12e6182cfc088 returned 404 (not running); devin-handoff launched after small banks."
- item: "Force-reindex the 10 small Ada banks (POST /v1/vector-reindex {collection, force:true, async:true})"
  status: partial
  note: "All 10 launched; 3 at @768=0, 7 still draining (27 @768 docs left total)."
- item: "Handle ada-ha-bank-devin-handoff (targeted doc-level re-add/reindex for ~351 legacy docs)"
  status: done
  note: "All 351 @768 docs re-embedded via delete+add (err=0); verified @768=0."
- item: "Verify 0 hits at @768 via python3 scripts/mddb/probe-vector-dims.py --fail-on-768"
  status: partial
  note: "devin-handoff and 3 small banks at @768=0; 7 small banks still draining (27 @768 docs remaining)."

lessons:
- "POST /v1/add on an existing doc with unchanged contentMd skips re-embedding due to content-hash deduplication; targeted doc-level re-embed requires POST /v1/delete followed by POST /v1/add."
