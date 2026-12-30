# Dispatch outcome — mddb-reversible-near-dup-merge-job-for-j-f3f614

Date: 2026-12-31 · Host: tony-macbook · Branch: `dispatch/20261231-001725-follow-up-from-mddb-data-conso` · Commit: `cdaad281430` (not pushed, per rails)

## What changed

- **`scripts/mddb/dedup-merge.py`** (new, ~840 lines, pure stdlib) —
  reversible near-duplicate merge job for MDDB banks:
  - `scan` — three tiers: `exact` (content_sha groups), `text`
    (client-side word-shingle MinHash, 64 perms + LSH banding over
    `/v1/export`, TH=0.85, clique-guard), `vector` (server
    `/v1/find-duplicates` similar @ cosine≥0.98, capped — report-only).
  - `apply` — stamp-only merge: `status=superseded`, `merge_group`,
    `merged_into`, `superseded_by`, `dedup_mode/score/prev_status/at/
    job`. `PATCH /v1/update` sends full merged meta (it replaces the
    whole map). Two-phase assignment dedupes `(key,lang)` across
    groups and never stamps a canonical.
  - `revert` — restores prior meta from the scan JSON; idempotent,
    `(key,lang)`-deduped; `(absent)` sentinel reverts byte-faithfully.
  - `gate` — recall-eval golden set before/after (vector + fts).
- **`tests/mddb/test_dedup_merge.py`** — 20 unittest tests, all pass
  (stamp/revert roundtrip incl. absent-status sentinel, idempotency,
  canonical ordering, grouping).
- **`docs/reports/2026-12-31-mddb-dedup-shakedown/`** — scan JSON
  (733 groups), gate before/after JSONs, README.
- **`docs/ssot/jobs/mddb/2026-12-31-dedup-merge-job-shakedown.yml`** —
  runbook/decision record with ops notes and next steps.

## Shakedown result (ada-ha-bank-devin-tony, 4486 docs)

- Scan: exact 33 groups/83 members; text 250 groups/799 members
  (223 clique auto-eligible, 27 chain-suspect → proposals); vector
  450 groups/2499 members → all proposals (cross-session topic-similar,
  not same-fact).
- Apply: **246 stamped, 18 skipped, 0 failed** (~35s). Live spot-check:
  prior meta fully preserved + all `dedup_*` fields present.
- Gate: vector r@10 **0.5 → 0.5**, fts **1.0 → 1.0** — identical recall.
- Revert dry-run: **246 restored == 246 stamped** (after dedupe fix).
- `ada-ha-bank-devin-handoff` (102k docs) **untouched** — awaiting
  review/go; est. text-scan ~30–45 min client-side.

## Key design findings (why the spec's suggested path pivoted)

- `/v1/find-duplicates` `similar` AND `minhash` are both O(n²)
  server-side; REST can't return on big collections (30s write
  timeout). `/v1/export` carries no vectors → client-side cosine LSH
  impossible → text-shingle MinHash+LSH is the scalable path.
- `/v1/export` has no offset/cursor — `maxDocs` is a fixed prefix.
- `PATCH /v1/update` replaces the WHOLE meta map and has a
  commit-but-drop quirk (retry added).
- urllib chunked export reads flake mid-stream → script shells to curl
  with retries.

## How to verify

```
python3 -m unittest tests.mddb.test_dedup_merge   # 20 tests
python3 scripts/mddb/dedup-merge.py scan --collection ada-ha-bank-devin-tony ...
python3 scripts/mddb/dedup-merge.py revert --collection ada-ha-bank-devin-tony \
  --groups docs/reports/2026-12-31-mddb-dedup-shakedown/ada-ha-bank-devin-tony-dedup-20261230-173915.json --dry-run
# expect: revert (dry) done: 246 restored ...
```

Live evidence: `GET /v1/get?collection=ada-ha-bank-devin-tony&key=...`
on any stamped doc shows `status=["superseded"]` + `dedup_*` fields;
`gate-devin-tony-{before,after}.json` show identical recall.

## spec_coverage

- item: "shard /v1/find-duplicates (~5k docs/call via gRPC :11024) or use mode=minhash for scale"
  status: done
  note: "Pivoted — verified live that BOTH similar and minhash modes are O(n²) server-side and REST cannot return on big collections; built client-side shingle MinHash+LSH over /v1/export instead (scales; ~73s/4.4k docs). Vector tier kept server-side but capped + report-only. No grpc/numpy on this host."
- item: "merge = REVERSIBLE stamp only — status=superseded + merge_group=<canonical> + merged_into, never hard-delete"
  status: done
  note: "dedup-merge.py apply stamps status/merge_group/merged_into/superseded_by + dedup_prev_status sentinel; revert restores byte-faithfully; 246 stamped live on devin-tony, revert dry-run = 246."
- item: "threshold from a stated error budget — 0.95 too loose; exact content-hash first then higher cosine bar or human review"
  status: done
  note: "exact auto-merges; text auto-merges only clique-verified groups (MinHash ~0.85); vector tier (cosine≥0.98) and non-clique text groups are proposals only — 477 groups left for human review."
- item: "shakedown on ada-ha-bank-devin-tony (4.4k docs) before touching devin-handoff"
  status: done
  note: "Full scan+apply+gate+revert-dry on devin-tony; devin-handoff (102k) untouched."
- item: "gate every batch through the recall eval golden set before/after"
  status: done
  note: "dedup-merge.py gate subcommand; gate-devin-tony-{before,after}.json — vector r@10 0.5→0.5, fts 1.0→1.0, green."

## lessons

- MDDB `PATCH /v1/update` replaces the WHOLE meta map — stamps must send full merged meta; it also commit-but-drops occasionally, retry.
- `/v1/find-duplicates` similar AND minhash are both O(n²); `/v1/export` has no vectors and no offset/cursor — client-side text MinHash+LSH is the only scalable dup path on this plane.
- `/v1/export` via urllib chunked reads dies mid-stream on big banks — shell to curl with retries.
- A doc can sit in multiple dup groups (exact+text overlap): dedupe apply/revert by (key,lang) and never let a canonical be stamped as a victim.
- Server `similar` groups on session banks are topic-similar, not same-fact — force vector-tier results to proposals; auto-merge only exact + clique-verified text.
