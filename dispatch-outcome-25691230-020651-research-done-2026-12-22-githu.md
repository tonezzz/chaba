# Dispatch outcome — mddb-data-consolidation-eval (run 25691230-020651)

## What this run did

Executed the production change Tony approved via board request
`ops-plane-quantization-flip-needs-an-mdd-67bb56` ("Bundle: one restart
sets quantization=int8 on devin-handoff+devin-tony AND extends
MDDB_VECTOR_ALGORITHMS for sq4 eval").

- **sq4 half: already resolved** — MEM-3645
  (`mddb-ops-plane-sq4-bq-vector-algorithm-e-f8ba5b`) ran the eval on the
  con01 follower and returned verdict *do not enable sq/sq4* (768-dim
  legacy collections silently return total=0; `auto` would pick sq for
  both whales). No env change made; `MDDB_VECTOR_ALGORITHMS` stays
  `flat,quantized`.
- **int8 half: executed, measured, FAILED the recall gate, rolled back.**

### Execution detail

1. Source-verified on the deployed build (`persist-quantized@906cea45` =
   `localhost/mddb:2.19.14-quantpersist`): `planSearch(QuantizedDefault)`
   remaps `""`/`"flat"` → `"quantized"` once the index is populated — flat
   becomes unreachable; without `diskOnlyVectors` there is no float32
   rescore. Applied the cms-proven pattern instead: `quantization=int8 +
   diskOnlyVectors=true + retrieval.oversample=10` (oversample is
   hard-capped at 10.0).
2. Baseline captured first: 8 probe queries × both collections via
   `queryVector` (server-side embed pool too flaky; bge-m3 has no task
   prefix so `/api/embed` vectors are bit-identical) + the 5 stored
   devin-handoff golden queries. Flat golden r@10 = 0.0 on real corpus
   (dedup pollution, previously diagnosed).
3. One `systemctl --user restart mddb.service` on idc03 — index load 26s,
   RSS 3.87GB → 2.07GB, quantized .ann checkpoints 156+109MB.
4. **Result: top-10 Jaccard vs flat ≈ 0.0–0.33** on both collections;
   rescored scores ~0.05 lower — flat's true top-10 fell outside the
   quantized top-100 candidate set. int8 global calibration over 137k
   near-dup vectors is too coarse; oversample cannot exceed 10. The
   607-doc scratch A/B could not predict this.
5. Rolled back: configs restored, second restart — stale quantized .ann
   checkpoints resurrected the index anyway (bug, carded MEM-3689),
   deleted both `.ann` files under `podman unshare`, third restart.
   **Final state verified: algorithm=flat, Jaccard = 1.0 on all probes
   (byte-identical top-10), quantization=float32, queue empty.**

## Deliverables

- Report addendum: `docs/reports/2026-12-29-mddb-data-consolidation-eval.md`
  §"Addendum 2026-12-30" (committed `d67510845bb` on this dispatch branch)
- Raw artifacts: `docs/reports/mddb-eval-2026-12-30/*.json`
- New card: `mddb-fork-stale-quantized-ann-checkpoint-db70e3` (MEM-3689) —
  quantized checkpoint reloads after config rollback, serving stale int8
  un-rescored.

## Verdict for the arm

int8/int4 + diskOnly on the whale banks is **NO-GO at the oversample
cap** — silent candidate-set churn on the banks Ada actually searches.
The RAM win (~1.8GB) is not worth it. Revisit only with (a) per-collection
quantization calibration, (b) higher oversample cap for diskOnly
collections, or (c) after DEDUP-MERGE shrinks the near-dup density that
causes the churn.

## spec_coverage

- item: "(1) QUANT-TIER: per-collection vectorAlgorithm eval, gated by recall benchmark"
  status: done
  note: >
    int8+diskOnly evaluated at FULL corpus on both whale banks (prior
    dispatch only had 607-doc scratch A/B) — failed recall-stability gate,
    rolled back, evidence in report addendum. sq/sq4/bq covered by
    MEM-3645 (verdict: don't enable). Per-collection vectorAlgorithm
    remains `flat,quantized` on ops plane.
- item: "Benchmark layers A/B/C + evidence bar (same golden set, >=3 seeds, report deltas)"
  status: partial
  note: >
    Layer A done (per-collection probes + stored golden set, before/after
    deltas reported). Layer C proxy = top-10 key Jaccard + score deltas.
    Layer B (bank=all bench) not re-run — belongs to
    memory-recall-bench-v1 post-arm. Seeds: N/A — flat and quantized
    search are deterministic brute-force scans (no ANN sampling); single
    pass is the full distribution.
- item: "Arms 2-5 (DEDUP-MERGE, EMBED-SKIP, TIERING, CHUNK/HYGIENE)"
  status: done
  note: >
    Covered by prior dispatch 25691229-185544 (merged): dedup measured
    (39.9% of handoff sample in >=0.95 groups), embed-skip verdicts per
    collection, tiering map, chunk hygiene — see main report body.
    Follow-ups already carded: MEM-3645 (done), MEM-3646 (reversible
    dedup), mddb-fork-vector-skip card referenced in spec.

## How to verify

- Prod state: `curl :11023/v1/vector-stats` → both collections
  `quantization: float32`, no `diskOnlyVectors`, `indexPersistence`
  absent; vector-search resolves `algorithm: flat`.
- Recall parity: `docs/reports/mddb-eval-2026-12-30/qv-baseline.json` vs
  post-rollback probes — Jaccard 1.0 (re-run any queryVector probe).
- Report: `docs/reports/2026-12-29-mddb-data-consolidation-eval.md`
  addendum section.

## Notes / risks

- con01 mddb-follower was already snapshot-resyncing before this session
  (leader log divergence from the idc03 rebuild, per MEM-3645); my two
  restarts reset its attempt — it retries automatically, ~8.4GB snapshot.
  Not caused by this work but worth watching.
- `/v1/eval` on `ada-ha-bank-devin-handoff` returns empty reply (curl 52)
  — endpoint bug on the 137k-chunk collection, unrelated to the flip.
- Embed pool remains saturated/flaky (504s); text-query vector-search
  intermittently 400s on embed timeout — pre-existing condition.

lessons:
- "QuantizedVectorIndex checkpoint (.ann) reloads regardless of current collection quantization config — removing quantization + restart is NOT enough; delete mddb.db.ann/<collection>.ann or the stale int8 index silently serves un-rescored. Carded MEM-3689."
- "On mddb 2.19.14-quantpersist, planSearch(QuantizedDefault) remaps flat/auto→quantized for ANY populated quantized collection — 'keep flat as fallback' is impossible once quantization is set; diskOnlyVectors=true is required for the exact-rescore path."
- "int8 quantization recall is scale-dependent: perfect Jaccard on a 607-doc replica, ~0.1 top-10 Jaccard on the real 137k-chunk near-dup-dense whale — scratch A/B cannot clear quantization arms; oversample is hard-capped at 10."
- "mddb restarts on idc03 are cheap (~5-26s index load) but each one resets the con01 follower's binlog/snapshot resync — batch config changes into one restart."
