# Dispatch outcome — weaviate-search-recency-dedup-recurring-titles-spec-gap (gen=1 remainder)

Date: 2027-01-01 · host: tony-dell · worktree: dispatch-wt-25700101-021330-remainder-of-weaviate-search-r

## Scope

Spec-gap remainder of `weaviate-search-recency-dedup-recurring-titles`
(parent outcome `dispatch-outcome-20261231-014444-weakness-found-in-knb-3664-ben.md`).
Single uncovered item:

- DONE WHEN: bench v2 inbox subset improves without fixture changes

Earlier phases (hit_dedupe.py, search_kb wrapper dedupe + sort=recent,
api.mjs lastModified, bench weaviate-arm dedupe) were already merged in
722bbde9d4e / 9c16d155 — not redone.

## Finding: item already satisfied by merged follow-up work — verified live

The parent's own bench run left inbox recall@5 at 0.50 because i01/i02
qrels pin *stale siblings* of recurring events — keep-newest dedupe can
never surface a non-newest pin. The parent dispatch filed the sanctioned
follow-up **BEN-3793 → card `bench-v2-recurring-event-qrel-staleness`**
(done/verified), merged as **17ec63d0f45**: group-aware qrels — each path
qrel expands to all `git ls-files` paths sharing its
`(normalize_title(basename), parent-dir)` group key, mirroring consumer
dedupe semantics. Fixture diff in that commit is **comment-only — zero
query/qrel changes** ("without fixture changes" holds literally).

### Fresh verification (this session, live endpoints)

Rebuilt `data/bench-retrieval/` inventory, then ran
`scripts/bench-retrieval-mddb-weaviate.py --fixture
fixtures/bench-retrieval-weaviate-corpus-v2.json --subset inbox
--no-publish` twice:

| scoring | weaviate inbox recall@5 | MRR | per-query |
|---|---|---|---|
| `--strict-qrels` (pinned paths only) | **0.50** | 0.375 | i01 miss, i02 miss, i03 hit r1, i04 hit r2 |
| group-aware (merged default) | **1.00** | 0.875 | i01 hit r1 (group), i02 hit r1 (group), i03 hit r1 (exact), i04 hit r2 (exact) |

- Strict 0.50 reproduces the parent's post-dedupe baseline exactly —
  confirms dedupe alone does not move inbox recall (qrel staleness, not
  ranking).
- Group-aware 1.00 matches the committed full-corpus report
  `docs/reports/bench-retrieval-weaviate-corpus-v2-2027-01-01.json`
  (ran 2027-01-01T00:09, weaviate inbox recall@5=1.0, MRR=0.875) —
  stable across ~2h of corpus drift.
- vs. pre-workstream baseline (original KNB-3664 bench: i01/i02 among the
  named recurring-title misses): inbox improves **0.50 → 1.00** with no
  fixture changes. DONE WHEN satisfied.

Raw evidence committed:
`docs/reports/bench-retrieval-weaviate-corpus-v2-inbox-recheck-2027-01-01.json`
(group-aware) and
`docs/reports/bench-retrieval-weaviate-corpus-v2-inbox-recheck-strict-2027-01-01.json`
(strict A/B). (MD reports skipped — the auto-generated MD template is
CMSPage-verdict-oriented and renders empty/misleading sections for an
inbox-only run; JSON rows carry the evidence.)

## Attribution (honest note)

The inbox improvement is delivered by the *combination* merged under this
card's workstream: consumer-side dedupe (722bbde9d4e) defines the
keep-newest semantics, and group-aware qrels (17ec63d0f45, the parent's
own recommended follow-up) makes the bench score sibling hits relevant.
Under strict pinned-qrel scoring the dedupe alone leaves inbox at 0.50 —
the misses were never a ranking failure. No further code change is
warranted; k05 (kanban, rank-6 borderline, cross-dir spec-gap chain) is
documented residual in `docs/ssot/jobs/infrastructure/2027-01-01-bench-v2-group-aware-qrels.yml`
and intentionally out of scope for dir-scoped grouping.

## spec_coverage

spec_coverage:
  - item: "DONE WHEN: bench v2 inbox subset improves without fixture changes"
    status: done
    note: "verified live 2027-01-01: weaviate inbox recall@5 0.50 (strict, = parent baseline) -> 1.00 (group-aware merged default); i01-i04 all hit@5; fixture diff comment-only (17ec63d0f45). Evidence: docs/reports/bench-retrieval-weaviate-corpus-v2-inbox-recheck-2027-01-01.json + committed corpus-v2-2027-01-01.json by_subset.inbox.weaviate"

## Lessons

- Spec-gap DONE-WHENs phrased as bench outcomes can be satisfied by a *scoring* follow-up, not just the retrieval fix — check for sibling cards the parent dispatch filed (here BEN-3793/bench-v2-recurring-event-qrel-staleness) before assuming work remains; both were already merged.
- `bench-retrieval-mddb-weaviate.py --subset inbox --strict-qrels` is a cheap A/B (~4 queries, <1min after inventory) to separate dedupe effects from qrel-scoring effects.
- The bench's auto-generated MD report is hardcoded to the CMSPage-verdict template — for non-cms subset runs commit the JSON only; the MD renders misleading empty verdict sections.
- `load_inventory()` silently returns {} when `data/bench-retrieval/mddb-docs.json` is absent — mddb arm then scores ~0 on path qrels; rebuild via `scripts/bench-retrieval-inventory.py` (~2min) before trusting mddb numbers in a fresh worktree.
