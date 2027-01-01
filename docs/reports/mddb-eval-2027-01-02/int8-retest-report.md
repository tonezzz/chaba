# mddb int8+diskOnlyVectors retest — ada-ha-bank-devin-handoff (deduped corpus)

- **Card:** `mddb-devin-handoff-int8-retest-deduped-corpus` (follow-up to MEM-3012/MEM-3645)
- **Date:** 2027-01-02 (+07)
- **Target:** mddb leader idc03 `:11023`, collection `ada-ha-bank-devin-handoff` only
- **Prior run:** 2026-12-30 flip failed (top-10 Jaccard 0.0–0.33) — root cause: int8
  global calibration over ~137k near-duplicate `job/*` vectors; dedup-merge has since
  stamped the dup corpus `superseded` (gate r@10 0.0 → 1.0).

## Verdict: KEEP

| arm (filterMeta) | top-10 Jaccard vs flat baseline | golden recall@10 |
|---|---|---|
| `active` (`status=active` — consumer path) | **1.0000** (13/13 queries, min 1.0) | **1.0** |
| `all` (no filter — raw index view) | 0.2659 mean (min 0.0) | 1.0 |

- `flat-active` scores are **bit-identical** to the flat baseline: 130/130
  key+score pairs, max |Δscore| = 0.000000. diskOnlyVectors' exact float32
  rescore reproduces flat exactly on the deduped active corpus.
- The `all` arm keeps the old failure signature (Jaccard ~0.27 ≈ prior 0.0–0.33):
  the ~86k `superseded` near-dup vectors are still **in the vector index** —
  dedup-merge changed meta, not the index. `filterMeta status=active` is what
  removes the confound (it is also what every recall-sensitive consumer uses:
  dedup-merge gate, ada-voice memory_ops recall filter, recall-canary,
  session_recall, memory-standard). Unfiltered vector-search on this bank was
  already returning superseded `job/*` dumps as top hits before the flip.
- Threshold check: card says keep if Jaccard ≥ ~0.9. On the consumer path it is
  1.0 → **keep**. The unfiltered number is reported honestly below and carded
  as a follow-up (see Caveats).

## Method

- Driver: `scripts/mddb/eval_int8_retest.py` (new). Embeds each query once via
  the ollama proxy `/api/embed` (bge-m3 has no task prefix → bit-identical to
  mddb's RoleQuery embed; same trick as `eval_algo_arms_qv.py`), then runs
  `/v1/vector-search?queryVector=…&topK=10` per arm — no server-side embed,
  immune to embed-proxy flakiness.
- Arms: algorithms `flat` (+`quantized` post-flip) × filters `active`
  (`filterMeta {"status":["active"]}`) / `all` (none).
- Queries: the same 8 probe queries as the 2026-12-30 `qv-baseline` run + the 5
  golden queries from `docs/reports/mddb-eval-2026-12-30/handoff-evalset.json`.
- Artifacts (this directory):
  - `flat-baseline.json` — pre-flip capture (algos=flat, both filters)
  - `int8-after.json` — post-flip capture (algos=flat,quantized, both filters)
  - `jaccard-vs-flat.json` — per-query Jaccard table
  - `config-before.json` / `config-put.json` — config rollback reference
  - `embeddings.json` — cached query vectors

## What was done

1. Baseline capture on the deduped corpus (flat, both filter arms).
   Golden r@10 = **1.0** on both arms (was 0.0 on the polluted corpus).
2. Merge-PUT `/v1/collection-config` for `ada-ha-bank-devin-handoff` only:
   `quantization=int8`, `diskOnlyVectors=true`, `retrieval.oversample=10`.
   `evalSet` (5 golden queries) + `maxRevisions=10` verified preserved post-PUT.
   `ada-ha-bank-devin-tony` untouched (still float32).
3. Restart via governed path: `ansible-run.sh playbooks/unit-lifecycle.yml
   --limit idc03 -e unit_name=mddb.service -e unit_scope=user
   -e unit_state=restarted -e unit_lifecycle_apply=true -e card_id=…`.
4. Waited for async index rebuild — journal:
   `vector index loaded documents=91061 collections=39 elapsed=20.6s
   algorithms="flat, quantized"` (06:07:04 +07). **Gotcha:** searches return
   empty results during the rebuild window — do not eval in the first ~30s
   after restart.
5. Post-flip capture + Jaccard compare (above).

## Resource delta (this collection only)

| metric | before | after |
|---|---|---|
| `systemctl --user show mddb.service MemoryCurrent` | 3,542,409,216 (3.54 GB) | 3,088,752,640 (3.09 GB) |
| delta | — | **−0.45 GB (−13%)** steady state |
| quantized checkpoint | none | `mddb.db.ann/ada-ha-bank-devin-handoff.ann` = 115,813,335 B (~110 MB), `indexes:["quantized"]`, written 2026-01-01T23:07:06Z |
| vector-stats | `quantization=float32`, 101,659 chunks | `quantization=int8`, `diskOnlyVectors=true`, `retrieval.oversample=10`, 101,665 chunks |
| query latency (queryVector path, no embed) | flat-active 8–19 ms, flat-all 48–106 ms | flat-active 38–72 ms, flat-all 175–244 ms |

Latency roughly doubles/triples — that is the diskOnly float32 rescore cost
(one batched BoltDB read per query), same trade the cms fleet already accepted.

## Caveats / follow-ups

- **Unfiltered vector-search drift (Jaccard 0.27):** superseded near-dup
  vectors still occupy the quantized candidate window. If unfiltered semantic
  search on this bank matters, the fix is index-side (exclude
  `status=superseded` docs from the vector index at write/reindex time) or
  API-side (default `filterMeta status=active`). Filed as a follow-up card.
- **Rebuild window:** post-restart searches return `n=0` (not an error) while
  the quantized index rebuilds async (~20 s for 101k chunks). Eval scripts must
  poll until results are non-empty.
- **Stale-checkpoint bug is fixed** in the running fork
  (`mddb-fork-stale-quantized-ann-checkpoint-db70e3`): the `.ann` now records
  `indexes:["quantized"]` and reloads correctly; no manual `.ann` deletion was
  needed this time.
