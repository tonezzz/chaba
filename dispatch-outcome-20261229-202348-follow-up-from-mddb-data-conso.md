# Dispatch outcome — mddb-ops-plane-sq4-bq-vector-algorithm-e-f8ba5b (MEM-3645)

## What was done

Evaluated mddb vector algorithms sq/sq4/pq/opq/bq per the parent consolidation
eval (MEM-3012), pivoting from the specced prod-leader restart to the **con01
read-only follower** (`mddb-follower.service`, :11123) — same image
(`localhost/mddb:2.19.14-quantpersist`), same replicated ~252k-chunk dataset,
no memory cgroup, zero prod blast radius. All numbers transfer; only the RAM
budget differs (extrapolated in the report).

**Deliverables**

- Report: `docs/reports/2026-12-29-mddb-vector-algorithm-eval.md` (committed
  `5f9ab6b2da3` on `dispatch/20261229-202348-follow-up-from-mddb-data-conso`)
- Harness: `scripts/mddb/eval_algo_arms_qv.py` (queryVector-based eval —
  embeds each golden query once, bypasses the flaky embed proxy and the
  per-config embed amplification of `/v1/eval`), `eval_algo_arms.py`,
  `analyze_algo_arms.py`, golden sets in `scripts/mddb/eval-golden/`
- Raw results: `data/mddb-algo-eval/qv1/`, `qv-small/` (gitignored data dir)

## Headline findings

1. **sq/sq4 are recall-identical to flat on uniform-dim collections** (perfect
   r@10 on projects/purchase/personal/github evalSets; ~0.7–1.0 top-10 Jaccard
   on the 137k-chunk whale) — BUT they **hard-gate on trained dimension**:
   `sameDimension()` keeps only the majority dim at Train and Search
   early-exits on `len(query) != dim` with **zero results, no error**.
2. **7 collections hold legacy 768-dim vectors** (fleet probe via
   queryVector@768/1024 vs `algorithm=sq`): `ada-ha-bank-devin-tony`
   (112,988 chunks — the #2 bank), bank-home, bank-ideas-tony,
   personal-nhong, nlm-answers-michael, code-patterns,
   scratch-replication-probe; 2 more collections train nothing at all.
   devin-tony is genuinely **mixed-dim** (768 majority + 1024 minority).
3. **`algorithm:"auto"` would pick sq for both whale banks** (>256 MB
   float32 footprint → `vectorTier`→sq) once enabled, and the MCP schema
   recommends auto — enabling sq/sq4 arms a silent-blackout trap on those
   collections for any auto/explicit caller.
4. **bq is the only safe add**: same per-vector dim gate as flat (returns
   results where sq/sq4 return none), recall = flat everywhere (Jaccard 1.0
   on devin-tony), ~+35–80 MB codes. But it buys nothing today — no client
   passes a non-default algorithm and flat is already ~1 s/query at this
   scale.
5. **pq/opq excluded**: k-means never converged (>45 min "still training" on
   250k chunks, two attempts) — impractical fleet-wide.
6. Latency: flat ≈1.0–1.1 s p50 on both whales; sq/sq4 *slower* (1.7 s) —
   they still scan all codes and exact-rerank; no speed win at this scale.
7. RAM: +~0.4–1.9 GB observed RSS delta for sq+sq4+bq on the follower —
   confirms the leader's MemoryHigh=3.8 GB concern for enabling all three.

**Verdict: do not enable sq/sq4 on prod as-is.** Re-embedding the 7 legacy
dim collections to bge-m3 is the real fix (devin-tony's 768-majority is
already dark to 1024-dim text queries under flat today — only fts/hybrid
cover it). mddb's own `embedding provenance changed` warning independently
flagged 2 of them post-restart.

## State left behind

- con01 follower: env **reverted** to `MDDB_VECTOR_ALGORITHMS=flat,quantized`,
  temporary `MDDB_HTTP_WRITE_TIMEOUT=900s` removed, restarted 23:02, index
  reloaded 2m19s (`algorithms="flat, quantized"`), flat search verified,
  RSS back to ~1.8 GB. `.bak-algo-eval` env backup kept on con01.
- Prod leader :11023: **untouched** — no restart, no env change.
- Follower replication: leader's log position diverged ("snapshot required",
  consistent with idc03 host rebuild — SSH host key changed mid-session,
  seen identically from mn01+con01); full snapshot resync in progress at
  session end. Read path healthy throughout.

## spec_coverage

- item: "pick a maintenance window / enable algorithms on mddb-ops quadlet + restart"
  status: not-done
  note: deliberately pivoted to con01 follower (same image+data, no prod risk); prod leader never touched — verdict says don't enable anyway
- item: "set MDDB_VECTOR_ALGORITHMS, restart, wait for vector index load"
  status: done
  note: done on follower quadlet twice (full 7-algo set, then reduced 5-algo set); reverted to flat,quantized after eval
- item: "run /v1/eval on devin-handoff + devin-tony across flat vs sq vs sq4 vs bq"
  status: done
  note: via queryVector variant of the eval (embed proxy too flaky for /v1/eval's per-config embeds); pq/opq excluded — training never converged; added 5 more stored-evalSet collections for clean recall signal
- item: "theme-drift check = top-10 key Jaccard + score deltas per query"
  status: done
  note: per-query Jaccard + mean |score delta| vs flat, 3 reps, in report §Theme-drift
- item: "revert env if recall collapses"
  status: done
  note: env reverted regardless — sq/sq4 proven unsafe on 7 collections; follower verified back on flat,quantized

## How to verify

- Report tables vs `data/mddb-algo-eval/qv1/summary.json`,
  `qv-small/summary.json`, `qv1.log`, `qv-small.log`
- Dim audit: `queryVector` probes at 768/1024 vs `algorithm=sq` per collection
  (repro script inline in session; results in report §Dimension audit)
- Follower state: `ssh con01 'systemctl --user status mddb-follower;
  journalctl --user -u mddb-follower | grep "algorithms restricted"'` →
  `enabled="[flat quantized]"`

## Follow-ups (carded separately)

- Re-embed the 7 legacy-dim collections to bge-m3 (devin-tony vector search
  is already partially blind under flat today).

lessons:
- "/v1/eval embeds once per config per query — under a flaky embed proxy use queryVector + local scoring instead (bge-m3 has no task prefix, so external /api/embed vectors are bit-identical)."
- "sq/sq4/pq/opq sameDimension() keeps only the majority vector dim at Train and hard-gate query dim at Search — silent total=0 on mixed/stale-dim collections; flat/bq gate per-vector instead."
- "MDDB_HTTP_WRITE_TIMEOUT default ~30s silently drops long /v1/eval responses — bump it for multi-config evals."
- "pq/opq k-means does not converge on 100k+ chunk collections (>45min still-training); sq/sq4/bq train in seconds-minutes from stored vectors."
- "idc03 SSH host key changed mid-session (consistent across mn01+con01) and its replication log diverged — likely host rebuild; follower needs full snapshot resync, verify before promoting it as DR."
