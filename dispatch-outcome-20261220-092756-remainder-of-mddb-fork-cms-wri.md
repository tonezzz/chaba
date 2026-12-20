# Dispatch outcome — mddb-fork-cms-write-path-backpressure-spec-gap (REMAINDER: item 3)

## What changed

Deliverable for the single uncovered spec item — **3. VECTOR CHECKPOINT
COVERAGE** — is now execution-ready tooling + a source-verified runbook;
the live rollout itself is a prod mutation on idc03 mddb-cms :11027 that
needs Tony's approval and a healthy window (service is wedged as of
~09:40+07). Board request `item-3-vector-checkpoint-coverage-is-rea-722a4d`
raised on the card with 4 options (recommended: staged pilot
chaba-docs → recall check → fleet).

**New:** `scripts/mddb/cms-quantization-rollout.py` — the rollout tool:
`plan` (per-collection quantization/diskOnly state), `apply`
(GET-merge-PUT `{quantization:int8, diskOnlyVectors:true}`; dry-run
default, `--yes` to write, `--all` fleet pass, job-runs always skipped,
per-collection failure isolation), `restart` (ssh systemctl --user
restart mddb-cms.service + /health wait), `verify` (`.ann` listing via
`ssh idc03 podman unshare ls` + vector-stats progress), `run` (pilot
path: apply+restart+verify for one collection). `--two-step` /
`--no-disk-only` supports the zero-degradation variant.

**Updated:** `docs/ssot/jobs/mddb/2026-12-20-mddb-write-backpressure-spill-checkpoints.yml`
— item3 section rewritten with fork-source-verified semantics (below)
plus live-state and boot-measurement evidence.

## Source-verified findings (mddb-fork @7014ae66 on tony-dell)

- Only `QuantizedVectorIndex` populates for `quantization=int8|int4`
  collections and is the sole `Persistable` on the cms plane
  (`MDDB_VECTOR_ALGORITHMS=flat,quantized`) → only those collections get
  `<name>.ann` checkpoints. Confirmed live: `.ann/` holds only
  `chaba-glossary.ann`.
- `diskOnlyVectors` is **recall-safe**: search = quantized brute-force
  oversampled candidates → exact float32 rescore from the BoltDB vectors
  bucket (`vector_diskonly.go`). RAM ~4x smaller (int8); disk-only
  collections populate ONLY the quantized index at boot and restore ONLY
  its checkpoint.
- `PUT /v1/collection-config` replaces the whole config → script
  GET-merges; `CollectionManager.Set` re-attaches evalSet/readOnly/
  corpus + nil quota/repository server-side, so merge-PUT can't clear
  them.
- Restart is the populate path: `collectionDiskOnly`/`getQuantType` are
  read live, so flags applied without a prompt restart break that
  collection's vector search until the quantized index fills.
  `POST /v1/vector-reindex` does NOT backfill it (disk-only stores
  float32; non-force reindex skips unchanged docs).
- Boot measurement (journal, 08:31 restart): `vector index loaded
  documents=354251 collections=20 elapsed=4m12.7s` — all
  `source=rebuilt reason="no checkpoint"`; job-runs alone ~2min.

## Live state at dispatch time

mddb-cms :11027 **wedged** — /health and /v1/add canaries time out,
`/v1/add` handlers at elapsed=29min, watchdog probes failing ~2min
cadence, gated auto-restart not firing (last restarts 05:04, 08:31).
idc02/con01 replication followers connection-refused. mddb.db file
57.4GB. Deployed image `localhost/mddb:2.19.14-embedstorm` — note:
`ssot.services.yml` pin comment says `2.19.14-quantpersist` (stale;
embedstorm @7014ae66 already contains persist-quantized 906cea45).

## Result / verification

- `python3 -m py_compile` clean; `apply` dry-run correctly REFUSED on
  the wedged API; `verify` correctly listed only `chaba-glossary.ann`
  live on idc03.
- NOT executed: the actual PUT+restart (prod mutation, service
  unreachable anyway). spec_coverage below is honest — item 3 stays
  **partial**: decision + verified runbook + rollout tool done; live
  rollout awaits approval + healthy window.

## How to verify after approval

```
python3 scripts/mddb/cms-quantization-rollout.py plan          # live state
python3 scripts/mddb/cms-quantization-rollout.py run --collection chaba-docs --yes
python3 scripts/mddb/cms-quantization-rollout.py verify        # <name>.ann appears
# recall: scripts/mddb/spike-cms-bge/golden_eval.py prod-index arm before/after
# fleet:  apply --all --yes && restart && verify
```

## spec_coverage

```yaml
spec_coverage:
  - item: "3. VECTOR CHECKPOINT COVERAGE — persist flat indexes or per-collection quantization rollout"
    status: partial
    note: "Config path chosen + source-verified; rollout tool scripts/mddb/cms-quantization-rollout.py + corrected runbook in trail doc. Live PUT+restart on idc03 mddb-cms NOT executed — prod mutation needs approval (board request item-3-...-722a4d pending) and service is currently wedged."
```

## Follow-ups / open

- Tony's answer on the rollout-path request → next dispatch (or operator)
  runs the pilot at a healthy window, then fleet `--all`.
- Fork image build (`feat/write-admission-backpressure` @38e1a9d0) still
  precedes any deploy of items 1+2 — unchanged from prior outcome.
- ssot.services.yml mddb-cms image-pin comment stale (quantpersist vs
  live embedstorm) — flagged in trail doc followups.

lessons:
- mddb PUT /v1/collection-config REPLACES the whole CollectionConfig — always GET-merge; CollectionManager.Set silently re-attaches evalSet/readOnly/corpus + nil quota/repository, so merge-PUT is safe for those.
- diskOnlyVectors flips live per query but the quantized index only fills at boot/reindex — apply flags and restart promptly or that collection's vector search breaks in the gap; vector-reindex does NOT backfill it (disk-only stores float32, non-force skips unchanged docs).
- QuantizedVectorIndex is a brute-force flat index — fine for content collections, but job-runs (~500k+ stored vectors despite embed-skip) would make it the slowest query path; keep telemetry collections unquantized.
- mddb-fork Persistable impls include HNSW/IVF/PQ/OPQ too — but cms runs MDDB_VECTOR_ALGORITHMS=flat,quantized so only the quantized index can checkpoint there; "persist flat indexes" is moot (flat state IS the bbolt vectors bucket).
- idc02/con01 mddb-cms followers were connection-refused during the wedge — no read replica to inspect collection state while the leader is down; journal 'vector index loaded' lines are the fallback inventory.
