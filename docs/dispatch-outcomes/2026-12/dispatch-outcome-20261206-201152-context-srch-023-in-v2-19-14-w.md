# Dispatch outcome — verify mddb 2.19.14 vector-index disk checkpoints (.ann) — attempt 2

Card: `verify-mddb-2-19-14-vector-index-disk-ch-b90655` (MEM-1918)
Date: 2026-12-06 · Host: con01 · Result: **CONFIRMED — attempt-1 findings still hold; no drift, no new action needed**

## Context

Attempt 1 (dispatch `20261206-194108`, merged `7f6077fb`) already completed
the verification ~19:50 and posted DONE comms. This attempt-2 run re-checked
live state ~20:15–20:20 to confirm nothing regressed and that the done
criteria still hold.

## Re-verification evidence (2026-12-06 ~20:20 +07)

| Bank | Host | `.ann` state | Verdict |
|------|------|--------------|---------|
| mddb-embed :11028 | idc02 | `/app/data/mddb.db.ann/` = **22 files, 116.9MB**; Up 41min; boot 19:36–19:39 logged `vector indexes read from their checkpoint` for **20 collections** at 51–282ms each | Checkpoints live |
| mddb (leader) :11023 | idc03 | no `*.ann`, no `mddb.db.ann/` dir | Expected — `MDDB_VECTOR_ALGORITHMS=flat,quantized` → no Persistable searcher |
| mddb-cms :11027 | idc03 | no `*.ann`, no `mddb.db.ann/` dir | Same structural reason |
| mddb-ops :11026 | idc03 | no `*.ann`, no `mddb.db.ann/` dir | Same structural reason |
| mddb-follower | con01 | no `*.ann`, no `mddb.db.ann/` dir | Same structural reason |

Extra idc02 containers checked and ruled out of scope: `mddb-ops`
(`tradik/mddb:2.15.3`, pre-SRCH-023, `mddb.db` only) and `mddb-lab`
(`tradik/mddb:2.19.8`, pre-SRCH-023).

## Delta vs attempt 1

- idc02 `.ann` dir unchanged: still 22 files / 116.9MB. Newest mtime 19:37
  (`ada-ha-bank-devin-handoff.ann.tmp` — the orphan from the SIGKILLed
  pre-restart run documented in attempt 1). No collection has rewritten a
  checkpoint since boot because none have accumulated the due-threshold
  writes on a quiet bank — consistent with the 2s-tick / change-gated
  writer design, not a stall.
- idc03 trio + con01 follower: still zero `.ann` artifacts, matching the
  code-path prediction (`persistables()` empty under flat,quantized).
- Gap card **MEM-2025** `srch-023-checkpoint-coverage-flat-quanti-7c6707`
  confirmed present on the board (column: backlog).

## Done-criteria assessment

- "checkpoint presence confirmed on >=2 banks": satisfied — idc02 embed
  alone holds 20 per-collection checkpoints; plus the structural finding
  explains the other four banks.
- "OR gap carded with evidence": also satisfied — MEM-2025 in backlog with
  the full evidence trail in `docs/ssot/jobs/mddb/2026-12-06-vector-index-checkpoint-verify.yml`
  (merged via `7f6077fb`).

No restart-test was repeated: attempt 1 correctly skipped it — the only
checkpoint-capable bank is embed (high-traffic embed lane), and the
flat,quantized banks cannot produce `.ann` regardless of restart.

## Deliverables this run

- This outcome doc only. No code/config/SSOT changes — verification
  re-check confirmed prior merged work.

## How to verify

```
ssh idc02 'podman exec mddb-embed ls /app/data/mddb.db.ann | wc -l'   # 22
ssh idc02 'journalctl --user -u mddb-embed.service --since "2026-12-06 19:00" | grep -c "read from their checkpoint"'  # 20
ssh idc03 'for c in mddb mddb-cms mddb-ops; do podman exec $c ls -d /app/data/mddb.db.ann; done'  # all absent (expected)
podman exec mddb-follower ls -d /app/data/mddb.db.ann                  # absent (expected, con01)
```

lessons:
- idc02 also runs non-fleet mddb containers (`mddb-ops` on tradik/mddb:2.15.3, `mddb-lab` on 2.19.8) — enumerate `podman ps` before assuming a host has one bank; check image tags before counting coverage.
- `.ann` mtimes stay frozen between checkpoint writes on quiet banks (change-gated writer, 300s/50k-write due thresholds) — stale mtime is not a stall signal.
- Re-dispatch of an already-merged verify card: cheapest correct response is a live re-check + outcome doc, not repeating the full investigation.
