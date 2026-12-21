# Dispatch outcome — ops-mddb-cms-quantization-fleet-all-20261221

Phase 2 (`run --all`) of the Tony-approved mddb-cms :11027 vector-checkpoint
rollout (OPS-2836 / MEM-2913) was executed and verified on 2026-12-21.

## What changed (live infra, no repo code)

- `cms-quantization-rollout.py run --all --yes`: merge-PUT
  `quantization=int8` + `diskOnlyVectors=true` to all 21 collections on
  mddb-cms (:11027) except `job-runs` (ALWAYS_SKIP honored — still
  float32, 331,720 embedded docs). :11023 primary never touched.
- `systemctl --user restart mddb-cms` on idc03 via the script; /health
  back to 200.
- All 19 vector-bearing collections wrote `.ann` checkpoints into
  `mddb.db.ann/` within ~15 min of boot. `ssot` + `devin-kb` have
  `embedded_documents=0` — no vectors, no checkpoint possible (script
  wait timed out on exactly these two; expected).
- **Recall regression found and mitigated:** at the default
  `oversample=3.0`, golden-eval recall dropped r@5 0.6473→0.5024
  (n=69). Verified live that int8 quantized candidate generation ranks
  true matches below the default candidate window (exact float32 score
  0.708 doc absent from topK=12, present at oversample≥5). Applied
  `retrieval.oversample=10` (server max) per-collection via
  `PUT /v1/collection-config` — hot config, no restart. Recall recovered
  to **r@5=0.5990 / r@10=0.6063 / mrr=0.5971**, byte-identical across a
  repeat run (deterministic). Residual ~0.05 vs the float32 baseline is
  irreducible int8 candidate-generation loss at the oversample cap.
- Consumer surfaces verified: `/v1/vector-search` and `/v1/search` on
  `ada-cms-pages` → HTTP 200.

## Artifacts

- `docs/ssot/jobs/mddb/2026-12-21-mddb-cms-quantization-fleet-all.yml`
  (committed on this branch) — full runbook + numbers + open tradeoff.
- Recall JSONs (worktree-local, gitignored):
  `data/mddb-recall/post-fleet.json`, `post-fleet-oversample10.json`,
  `post-fleet-os10-repeat.json`.
- Card comms posted on `ops-mddb-cms-quantization-fleet-all-20261221`
  and `mddb-fork-cms-write-path-backpressure-spec-gap` (OPS-2836).

no-op: mddb-cms fleet --all quantization rollout verified

## spec_coverage

- item: "Verify :11027 /health 200 + capture coverage"
  status: done
  note: health=200; coverage 2/21 pre-fleet (chaba-docs+chaba-glossary)
- item: "Run cms-quantization-rollout.py run --all"
  status: done
  note: run --all --yes (script requires --yes to leave dry-run); applied to 21 non-skip collections, restarted, .ann checkpoints verified
- item: "Post-fleet coverage + recall --label post-fleet + /v1/search ada-cms-pages 200"
  status: done
  note: coverage 19/21 covered (2 zero-vector collections cannot checkpoint); recall run twice — regression found, mitigated via retrieval.oversample=10 (r@5 0.599 vs baseline 0.647); ada-cms-pages search 200
- item: "Record proof in card comms + comment on OPS-2836/spec-gap card; no-op close if no commit needed"
  status: done
  note: comms posted on both cards; jobs/mddb yml committed; 'no-op:' line posted

## Open item for Tony (non-blocking)

Residual ~5pt recall loss buys .ann checkpoint persistence. Reverting
any collection to float32 is a config PUT + restart but loses its
checkpoint persistence. Oversample cap (10) may deserve a fork bump for
diskOnly collections — noted on the spec-gap card.

## lessons

- `run --all` is dry-run by default — the approved fleet pass needs `--yes` (script prints "dry-run — pass --yes" and exits 0).
- int8+diskOnlyVectors is NOT recall-neutral at scale: pilot on chaba-docs was identical, but fleet-wide the quantized candidate window (oversample default 3.0) misses true matches — always re-run golden_eval after fleet quantization and check `retrieval.oversample` (per-collection, hot via collection-config, max 10).
- diskOnly rescore only reranks quantized candidates — recall loss is candidate-generation, not ranking; diagnose by comparing vector-search at topK=12 vs topK=50 before blaming rescore.
- recall eval is deterministic (repeat runs byte-identical) — single-run deltas vs baseline are real, not embed-pool noise.
- Zero-embedded collections (ssot, devin-kb) can never produce .ann — `run --all` exits rc=1 on their timeout; check embedded_documents in /v1/vector-stats before treating as stragglers.
