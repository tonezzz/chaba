# Dispatch outcome — verify mddb 2.19.14 vector-index disk checkpoints (.ann)

Card: `verify-mddb-2-19-14-vector-index-disk-ch-b90655` (MEM-1918)
Date: 2026-12-06 · Host: con01 · Result: **DONE — feature verified on idc02 embed; coverage gap carded as MEM-2025**

## What was checked

Post-`2.19.14-mem1904` rollout state on idc03 (leader `mddb` :11023, `mddb-cms` :11027, `mddb-ops` :11026), idc02 (`mddb-embed` :11028), con01 (`mddb-follower`), plus the checkpoint write path in mddb-fork (`fix/content-md-alias-mem1904`, `services/mddbd/vector_persist_checkpoint.go`).

## Findings

1. **Path correction**: checkpoints live at `/app/data/mddb.db.ann/` (`<db>.ann`), not `/app/data/.ann` as the card spec guessed. Per-collection layout would use `<collection>.db.ann` inside `mddb.db.d/`.

2. **Checkpoints work — proven end-to-end on idc02 embed** (the only bank without `MDDB_VECTOR_ALGORITHMS` restriction → all indexes incl. hnsw/ivf/pq/opq/sq/sq4):
   - `/app/data/mddb.db.ann/` = 22 files, 116.9MB.
   - Boot ~19:36 logged `vector indexes read from their checkpoint` for ~20 collections at 51–282ms each — the claimed restart payoff, live.
   - 3 collections lacked usable checkpoints and rebuilt/partial-rebuilt (`ada-cms-pages` missing pq/opq sections, `ada-ha-bank-devin-tony` none, `ada-ha-bank-devin-handoff` orphaned `.tmp` from the SIGKILLed prior run). Self-healing by design.

3. **idc03 leader/cms/ops + con01 follower: structurally zero checkpoints — not a bug.** All run `MDDB_VECTOR_ALGORITHMS=flat,quantized`. Neither `flat` (`VectorIndex`) nor `quantized` (`QuantizedVectorIndex`) implements `vec.Persistable` — upstream design: "the flat and binary indexes have nothing to keep — they are their vectors." `persistables()` is empty → `annStamp()==0` → the writer takes the forget+remove branch for every collection. `/v1/vector-stats` shows `indexPersistence.enabled=true`; ~25min after leader's index load there are still zero `.ann` artifacts, matching the code path exactly.

4. **Restart-test skipped (justified)**: cms :11027 runs flat,quantized → cannot have checkpoints → a restart would measure rebuild, not checkpoint load. Its index load this boot was ~10s anyway (17.7k docs); the earlier ~35–45min figure was embedding catch-up, unrelated to SRCH-023. Leader rebuild: ~40s for 266,870 docs / 65 collections.

5. **Write path** (for the record): `startCheckpoints()` after first vector load; 2s tick; due = changed AND (300s interval OR ≥50k vector writes with ≥10s spacing and ≤5% duty); collections still in the GO-047 trainer queue are skipped until trained or shutdown; `stopCheckpoints()` flushes all changed collections on clean stop. This rollout's stops were SIGTERM→SIGKILL (10s StopTimeout) so flush was skipped — periodic writes still cover it (idc02's `.tmp` orphan proves a write was in flight at kill).

6. **Side observation**: leader's unclean 19:40 stop triggered a full snapshot resync on the con01 follower (eval-predicted); con01 was still catching up at check time.

## Deliverables

- `docs/ssot/jobs/mddb/2026-12-06-vector-index-checkpoint-verify.yml` — full evidence trail.
- Gap card **MEM-2025** `srch-023-checkpoint-coverage-flat-quanti-7c6707` — decision: accept embed-lane-only coverage vs enable hnsw on restricted banks vs upstream QuantizedVectorIndex persistence.
- Final comms posted on the verify card.

## How to verify

```
ssh idc02 'podman exec mddb-embed ls /app/data/mddb.db.ann | wc -l'   # 22
ssh idc02 'journalctl --user -u mddb-embed.service --since today | grep "read from their checkpoint" | wc -l'  # ~20
ssh idc03 'podman exec mddb ls /app/data/mddb.db.ann'                  # absent (expected: flat,quantized)
podman inspect mddb-follower --format '{{range .Config.Env}}{{println .}}{{end}}' | grep VECTOR_ALGORITHMS
```

lessons:
- mddb .ann checkpoint path is `<db>.ann` (`/app/data/mddb.db.ann/`), NOT `/app/data/.ann` — card specs guessing paths should say "find it".
- SRCH-023 checkpoints require a Persistable searcher (hnsw/ivf/pq/opq/sq/sq4); banks pinned to `MDDB_VECTOR_ALGORITHMS=flat,quantized` get zero checkpoint coverage by upstream design — check the env before expecting `.ann`.
- podman quadlet stops hit the 10s StopTimeout → SIGKILL → unclean shutdown (binlog ".meta" warning, no checkpoint flush); periodic 2s-tick writer is the real coverage mechanism.
- mddb-fork lives on tony-dell `~/CascadeProjects/mddb-fork`; current branch was `fix/content-md-alias-mem1904` (the image being rolled out fleet-wide at verify time).
