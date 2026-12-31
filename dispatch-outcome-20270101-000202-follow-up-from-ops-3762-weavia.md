# Dispatch outcome — bench-v2-recurring-event-qrel-staleness

Card: `bench-v2-recurring-event-qrel-staleness` · follow-up from OPS-3762 ·
branch `dispatch/20270101-000202-follow-up-from-ops-3762-weavia` · 2027-01-01

## What changed

Option (a) — group-aware qrels — implemented in the bench scoring layer:

- `scripts/weaviate/hit_dedupe.py`: new public `path_group_key(path)` —
  the (normalize_title(basename), parent-dir) group key for a repo-relative
  doc path, mirroring `_group_key()` for Weaviate hits (title == basename
  per index-ssot.mjs).
- `scripts/bench-retrieval-mddb-weaviate.py`:
  - `build_path_groups()` — group_key → [paths] over `git ls-files`, once
    per run, no live calls (30,408 paths / 26,323 groups).
  - `expand_qrel_group()` — each path-like qrel (has `/`, no `|`) expands
    to every corpus path sharing its group key; cms specs untouched.
  - `score(..., exact_specs=)` — now reports `match`, `match_kind`
    (`exact`|`group`), and `cross_dir_siblings` (same normalized title in a
    DIFFERENT parent dir — diagnostic only, never counts relevant).
  - `--strict-qrels` flag for A/B runs; result JSON gains
    `group_aware_qrels`; rows gain `qrel_group_sizes`; MD report gains a
    "Recurring-event group qrels" table.
- `fixtures/bench-retrieval-weaviate-corpus-v2.json`: comment documents the
  grouping rule. **Zero query changes.**
- Job trail: `docs/ssot/jobs/infrastructure/2027-01-01-bench-v2-group-aware-qrels.yml`.
- Bench evidence: `docs/reports/bench-retrieval-weaviate-corpus-v2-2027-01-01.{json,md}`.

## Result — bench v2 rerun (live weaviate :8084 + mddb :11027)

| query | strict qrels | group-aware qrels |
|---|---|---|
| i01 retry-storm (1,095-sibling group) | miss | **HIT rank 1, match_kind=group** (sibling 2026-12-30-230152) |
| i02 dead-edge-idc02 (67-sibling group) | miss | **HIT rank 1, match_kind=group** (sibling 2026-12-30-194631; pinned file since deleted from git — expansion still resolves) |
| k05 spec-gap-238a7a | miss rank 6 | miss rank 6 — **explicitly grouped**: match_kind=exact (pinned archive card IS retrieved, borderline ranking miss) + cross_dir_siblings shows live sibling a36937 at rank 1 |

weaviate arm recall@5: **0.875 → 0.9583** (21→23/24), MRR 0.677→0.760.
mddb arm recall@5: 0.125 → 0.1875 (group expansion applies to its path:
docrefs identically). v1 fixture regression run (68 queries): all shared
qrels singleton groups — zero behavior change, no errors.

k05 nuance (corrects the card's premise slightly): under strict
(normalize_title, parent-dir) semantics its newer sibling a36937 lives in
`cards/` vs the qrel's `cards/archive/` — consumer dedupe keeps them
separate too, so it correctly does NOT count. The miss is a rank-6
borderline, now explicitly visible via `match_kind=exact` +
`cross_dir_siblings` rather than silently attributed to staleness.

## How to verify

```
python3 scripts/bench-retrieval-mddb-weaviate.py \
  --fixture fixtures/bench-retrieval-weaviate-corpus-v2.json \
  --no-publish --out /tmp/v2.json --out-md /tmp/v2.md
# i01/i02 rows show hit=True + match_kind=group; k05 shows rank=6 +
# cross_dir_siblings; compare with --strict-qrels for the A/B.
```

Unit-level: `python3 -m py_compile scripts/bench-retrieval-mddb-weaviate.py
scripts/weaviate/hit_dedupe.py`; `path_group_key`/`expand_qrel_group`/
`score` exercised on i01/i02/k05 fixtures above.

spec_coverage:
  - item: "implement option (a) group-aware qrels in weaviate_docrefs/score layer of scripts/bench-retrieval-mddb-weaviate.py — expand rel_refs to all fixture-corpus paths sharing qrel normalized title+dir, precomputed once from git ls-files, no live calls"
    status: done
    note: "build_path_groups() (git ls-files, once) + expand_qrel_group() feed score(); see diff + job doc 2027-01-01-bench-v2-group-aware-qrels.yml"
  - item: "bench v2 rerun shows i01/i02/k05 scoring as hits-or-explicitly-grouped"
    status: done
    note: "i01/i02 = hits match_kind=group rank 1; k05 = explicitly grouped via match_kind=exact rank 6 + cross_dir_siblings[a36937@1] — strict dir-scoping correctly excludes the cross-dir chain sibling"
  - item: "no fixture query changes"
    status: done
    note: "git diff on fixture = comment field only; all 24 query objects byte-identical"
  - item: "grouping rule documented in the fixture comment"
    status: done
    note: "comment now documents group-aware expansion, match_kind=group, cross_dir_siblings, --strict-qrels"

lessons:
  - "focus-inbox qrels can point at files DELETED from git after indexing — group expansion from git ls-files still resolves them via live siblings (i02)."
  - "hit_dedupe parent-dir scoping means kanban spec-gap CHAIN cards (cards/ vs cards/archive/ vs card-archive/) are deliberately separate groups — cross-dir staleness needs diagnostics, not looser grouping."
  - "Weaviate title == file basename, so path_group_key(basename, parent) is the exact consumer group key — no live calls needed for qrel expansion."
  - "git ls-files on the worktree is a fine corpus proxy: docrefs only contain actually-indexed hits, so non-corpus paths in a group are inert."
