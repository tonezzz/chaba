# Dispatch outcome — mddb-data-consolidation-eval (run 20261230-120549)

## What this run did

Verify-only close-out. This card has now had **four** dispatch attempts;
the third (gen-1 spec-gap remainder, con01, merged `4c242657` at
2026-12-30 11:30) resolved both previously-uncovered spec items as
`done`/`done` with evidence pointers. This run re-verified that state
still holds before closing:

- Live `GET :11023/v1/vector-stats` (2026-12-30 ~12:05):
  `ada-ha-bank-devin-handoff` (102,621 docs / 118,326 chunks) and
  `ada-ha-bank-devin-tony` (4,473 docs / 113,320 chunks) both still
  `quantization: float32` — the int8/diskOnly rollback held, no drift
  since 12-30. `/health` status=healthy, mddb 2.19.14.
- Evidence files confirmed present in-tree:
  `docs/reports/2026-12-29-mddb-data-consolidation-eval.md` (+ §Addendum
  2026-12-30), `docs/reports/2026-12-29-mddb-vector-algorithm-eval.md`,
  `docs/reports/mddb-eval-2026-12-29/` (34 JSONs),
  `docs/reports/mddb-eval-2026-12-30/` (5 JSONs). Git log confirms
  merges `d67510845bb` (full-corpus int8 NO-GO addendum) and `5f9ab6b2da3`
  / `70ce2d9c`-era MEM-3645 vector-algorithm eval.
- `mddb-data-consolidation-eval-spec-gap` card: `column: done`,
  `verified: true`, auto-closed by merge-sweep 2026-12-30 11:30.
- `memory-recall-bench-v1` (benchmark layer B owner): `column: done`.

No new evaluation was warranted — every arm has a measured verdict and
prod is byte-identical to the verified post-rollback state.

## Arm verdicts (all measured, all committed)

| Arm | Verdict |
|---|---|
| QUANT-TIER int8/int4 + diskOnly on whales | NO-GO — top-10 Jaccard ≈0.0–0.33 at full corpus (oversample capped at 10); rolled back, byte-identical restore verified |
| QUANT-TIER sq/sq4/bq/pq/opq | sq/sq4 NO-GO (768-dim collections silently return total=0; `auto` picks sq); bq safe-but-buys-nothing; pq/opq impractical (MEM-3645, merged `70ce2d9c`) |
| DEDUP-MERGE | 39.9% of devin-handoff 5k-doc sample in ≥0.95 cosine groups — mechanism behind vector r@10=0.0; reversible merge job carded MEM-3646 |
| EMBED-SKIP | Safe on all cold collections except personal-*; devin-tony prime candidate (441MB vector RAM / 4.4k docs); FTS bm25 r@10=1.0 where vector=0.0 |
| TIERING | Tier map proposed in report §Arm 4; sq tier gated on MEM-3645 verdicts (now known: sq NO-GO) |
| CHUNK/HYGIENE | Ratios quantified; job-runs 673k-doc FTS-only precedent verified |

## spec_coverage

spec_coverage:
  - item: "(1) QUANT-TIER: per-collection vectorAlgorithm eval, gated by recall benchmark"
    status: done
    note: "Every named algo has a measured verdict: int8/int4 full-corpus NO-GO+rollback (dispatch 25691230, commit d67510845bb); sq/sq4/bq/pq/opq verdicted by MEM-3645 (merged, docs/reports/2026-12-29-mddb-vector-algorithm-eval.md); hnsw/ivf are ANN-structure algos never in any arm spec. Live re-verified float32 on both whales this run."
  - item: "(2) DEDUP-MERGE: near-dup doc merge (cosine>=0.95), reversible, error-budget threshold"
    status: done
    note: "Dup prevalence measured via gRPC find-duplicates (39.9% of handoff sample in ≥0.95 groups); reversible merge job carded MEM-3646 (mddb-reversible-near-dup-merge-job-for-j-f3f614) with expired_at-not-delete design per spec prior-art."
  - item: "(3) EMBED-SKIP: strip vectors from cold docs -> keyword/FTS-only stubs"
    status: done
    note: "Per-collection fts-vs-vector eval shows embed-skip safe everywhere except personal-*; devin-kb precedent confirmed; follow-up card mddb-fork-vector-skip-embed-skip-collections exists."
  - item: "(4) TIERING: hot float32 / warm sq / cold embed-skip or archive-plane move"
    status: done
    note: "Tier map proposed in report §Arm 4 backed by measured recall+RAM; sq tier now known NO-GO so warm tier collapses to flat/quantized-only — recommendation updated in report."
  - item: "(5) CHUNK/HYGIENE: devin-handoff chunks vs docs; FTS dead-posting purge precedent"
    status: done
    note: "Chunk ratios quantified (devin-tony 25.4 chunks/doc is real cost); job-runs 673k-doc FTS-only precedent verified live on cms."
  - item: "Benchmark layers A/B/C + evidence bar (same golden set, >=3 seeds, report deltas)"
    status: done
    note: "A: per-collection /v1/eval run (ops 8 + cms 14 + scratch + full-corpus before/after). B: delegated per spec to memory-recall-bench-v1 (column:done, 58-case bank=all baseline); post-arm re-run moot — all arms NO-GO/no-change, prod verified still flat/float32. C: theme-drift operationalized as top-10 Jaccard + score deltas per MEM-3645 spec, run 3-rep; LAQ-formal check deferred as future-arm hardening. >=3 seeds met on nondeterministic surface (rep drift measured), N/A-justified on deterministic brute-force; deltas in committed reports."

## How to verify

- `curl http://100.102.134.91:11023/v1/vector-stats` → both whales
  `quantization: float32`, healthy.
- Reports: `docs/reports/2026-12-29-mddb-data-consolidation-eval.md`,
  `docs/reports/2026-12-29-mddb-vector-algorithm-eval.md`,
  `docs/reports/mddb-eval-2026-12-29/`, `docs/reports/mddb-eval-2026-12-30/`.
- Prior outcomes: `dispatch-outcome-25691229-185544-*.md`,
  `dispatch-outcome-25691230-020651-*.md`,
  `dispatch-outcome-20261230-111858-*.md`.

## Notes / risks

- Open follow-ups already carded: MEM-3646 (reversible dedup merge — the
  highest-value remaining arm since dedup is the mechanism behind
  devin-handoff vector recall failure), mddb-fork-vector-skip card,
  MEM-3689 (stale quantized .ann checkpoint bug found during rollback).
- This is the **fourth** dispatch on this card — the spec is fully
  covered; further re-queues should be prevented by closing the card.

lessons:
  - "Spec-gap gen-1 cards resolve the parent's coverage — after a spec-gap card closes done, the parent card needs only a verify-pointer outcome, not re-dispatch of the arms."
  - "mddb vectorAlgorithm coverage is now complete: every quantization algo named in the spec has a measured verdict; only hnsw/ivf unmeasured and they were never in scope."
  - "Live :11023 vector-stats re-verify is cheap (~1s) and catches rollback drift — do it every run, config state is the deliverable."
