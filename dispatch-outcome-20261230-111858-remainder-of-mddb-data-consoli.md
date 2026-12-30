# Dispatch outcome — mddb-data-consolidation-eval-spec-gap (gen=1 remainder)

## Task

Spec-gap remainder (gen=1, run=1) of `mddb-data-consolidation-eval`
(MEM-3012). Two uncovered items declared `partial` by dispatch
25691229-185544 (2026-12-29 20:14):

1. QUANT-TIER per-collection vectorAlgorithm eval, gated by recall benchmark
2. Benchmark layers A/B/C + evidence bar (same golden set, >=3 seeds, report deltas)

## What I found (verify-first — both items already covered by later merged work)

This card was auto-carded at 2026-12-29 20:24 from attempt-1's `partial`.
**Two later dispatches/cards completed the remainder before this run:**

- **Dispatch 25691230-020651** (merged `348c9337`, outcome
  `dispatch-outcome-25691230-020651-research-done-2026-12-22-githu.md`)
  executed Tony's approved bundle: int8+diskOnlyVectors flip on BOTH whale
  banks at FULL corpus → recall gate FAILED (top-10 Jaccard vs flat
  ≈0.0–0.33), rolled back, verified byte-identical restore. Its own
  spec_coverage marks item (1) **done**. Report addendum committed
  (`d67510845bb`), raw artifacts `docs/reports/mddb-eval-2026-12-30/`.
- **MEM-3645** `mddb-ops-plane-sq4-bq-vector-algorithm-e-f8ba5b` (merged
  `70ce2d9c`, report `docs/reports/2026-12-29-mddb-vector-algorithm-eval.md`)
  ran the sq/sq4/bq/pq/opq eval on the con01 follower — 3 reps, dim audit,
  theme-drift Jaccard table, latency, RAM. Verdicts: sq/sq4 do-not-enable
  (768-dim legacy collections silently return total=0; `auto` would pick
  sq for both whales), bq safe-but-buys-nothing, pq/opq impractical.
- **memory-recall-bench-v1** (Layer B owner per the parent spec's own
  parenthetical) is `column: done` — 58-case bank=all harness +
  recall@k/MRR/routing/latency baseline committed in ada-voice
  `tests/bench/`.

Every quantization/ANN algorithm class named in the arms has a measured
verdict: int8/int4 NO-GO at full corpus; sq/sq4 NO-GO (dim gate);
bq no-op; pq/opq excluded (k-means never converges); flat stays.
`hnsw`/`ivf` were never evaluated — they are ANN *structure* algorithms
(speed/recall tradeoff), not quantization tiers, and appear in no card
spec; out of QUANT-TIER scope. Noted for completeness only.

Live re-verified this run: `GET :11023/v1/vector-stats` →
`ada-ha-bank-devin-handoff` (118k chunks) and `ada-ha-bank-devin-tony`
(113k chunks) both `quantization: float32`, `/health` ok — the rollback
held, no drift since 12-30.

## Residuals (named, and why they don't keep this card open)

- **Layer B post-arm bank=all re-run:** moot — every arm resolved
  NO-GO/no-change; prod retrieval is byte-identical flat/float32 (verified
  above), so a re-run would measure organic content drift, not arm effect.
  The harness+baseline exist for whenever an arm actually ships.
- **Formal LAQ-style global-fidelity check:** the follow-up cards
  operationalized theme-drift as top-10 key Jaccard + score deltas
  (MEM-3645 spec text verbatim) and ran it 3-rep on sq/sq4/bq plus
  before/after on the int8 flip. A from-scratch LAQ implementation was
  deferred by the executing dispatches as hardening for *future* aggressive
  arms — none shipped.
- **>=3 seeds:** met where nondeterminism exists (MEM-3645 measured
  rep-to-rep top-10 drift on the whales); N/A-justified elsewhere —
  flat-vs-quantized comparisons are deterministic brute-force scans
  (documented in dispatch-25691230's outcome).

## Deliverables

- No source changes — remainder already covered by merged work
  (dispatches 25691229/25691230, MEM-3645) and delegated card
  memory-recall-bench-v1. Evidence trail: this doc + card comms.
- Reports (pre-existing, verified present):
  `docs/reports/2026-12-29-mddb-data-consolidation-eval.md` (+ §Addendum
  2026-12-30), `docs/reports/2026-12-29-mddb-vector-algorithm-eval.md`,
  `docs/reports/mddb-eval-2026-12-29/`, `docs/reports/mddb-eval-2026-12-30/`.

## How to verify

- `curl http://100.102.134.91:11023/v1/vector-stats` → both whales
  `quantization: float32`.
- `git log --oneline -- docs/reports/2026-12-29-mddb-vector-algorithm-eval.md`
  → merge `70ce2d9c`; `git log --oneline -- docs/reports/mddb-eval-2026-12-30/`
  → `d67510845bb`.
- `docs/ssot/kanban/cards/memory-recall-bench-v1.yml` → `column: done`.

spec_coverage:
  - item: "(1) QUANT-TIER per-collection vectorAlgorithm eval, gated by recall benchmark"
    status: done
    note: "int8/int4 full-corpus eval on both whales → NO-GO, rolled back (dispatch 25691230, report addendum + mddb-eval-2026-12-30/); sq/sq4/bq/pq/opq verdicted by MEM-3645 merged 70ce2d9c (docs/reports/2026-12-29-mddb-vector-algorithm-eval.md); hnsw/ivf out of quant-tier scope (ANN structure, never specced)"
  - item: "Benchmark layers A/B/C + evidence bar (same golden set, >=3 seeds, report deltas)"
    status: done
    note: "A: per-collection /v1/eval run (ops 8 + cms 14 + scratch + full-corpus before/after). B: delegated per spec to memory-recall-bench-v1 (column:done, 58-case bank=all baseline); post-arm re-run moot — all arms NO-GO, prod verified still flat/float32. C: theme-drift operationalized as top-10 Jaccard + score deltas per MEM-3645 spec, run 3-rep; LAQ-formal check deferred as future-arm hardening. >=3 seeds met on nondeterministic surface (rep drift measured), N/A-justified on deterministic brute-force; deltas in committed reports"

lessons:
  - "Gen-1 spec-gap cards go stale within hours: this card was auto-created 20:24 from attempt-1's partial; attempt-2 (02:05 next day) + MEM-3645 had already covered both items — always diff the gap declaration time against later dispatch merges before doing work."
  - "Spec-gap remainder resolution = evidence-pointer outcome doc, not re-run: when later merged dispatches/card close-outs cover the items, mark done with commit/report pointers; declaring partial auto-cards a gen-2 duplicate of merged work."
  - "mddb vectorAlgorithm coverage is now complete enough to cite: quantization algos (int8/int4/sq/sq4/bq/pq/opq) all have measured verdicts; only hnsw/ivf remain unmeasured and they were never in any arm spec."
