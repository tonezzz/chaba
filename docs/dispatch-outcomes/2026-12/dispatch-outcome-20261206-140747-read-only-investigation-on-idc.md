# Dispatch outcome — idc02-ollama-consumer-attribution (read-only)

## What was done
Read-only investigation of idc02's ollama :11434 (no restarts/kills), per card spec. Findings posted to card comms; trail written to `docs/ssot/jobs/infrastructure/2026-12-06-idc02-ollama-consumer-attribution.yml`; follow-up card **MEM-1880** (`embed-pool-shim-idc02-upstream-rebalance`) filed via board-api for the actual shim rebalance.

## Findings
1. **Who connects to idc02 :11434:** only idc03 (100.102.134.91) — the embed-pool-shim (:11436) racing connections, 4-6 ESTAB across repeated `ss` snapshots. 24h journal: 62,417× `POST /api/embed`, ~9 tags/version, zero chat/generate. idc02 is a PRIMARY pool upstream (28,051 wins / 465 fails / ~8.8s per embed). All MDDB planes (leader :11023, cms :11027, mddb-embed :11028 on idc02) embed via the shim — no direct consumer exists. Models resident: bge-m3 + nomic-embed-text. Cost ~180% CPU, idc02 load ~10.3.
2. **Queues:** leader :11023 = 2808/4000 (dropped 1), mddb-embed idc02 = 2207/4000 (dropped 0), cms :11027 = 11/4000. `mddb-vector-reindex` and `mddb-embed-probe` are idc03 units — absent on idc02. Reindex ran 10:47→SIGTERM 11:09 after shim 504s; not running now. embed-probe healthy.
3. **weaviate-embedding.service:** does NOT use ollama — local `SentenceTransformer(all-MiniLM-L6-v2)`, CPU-forced, CPUWeight=50.
4. **ssot.jobs.yml idc02 units referencing 11434/OLLAMA_HOST:** zero (source + rendered units). Side-finding: `ada-nest-heartbeat.sh` probes `127.0.0.1:11434` which always fails on idc02 (publish is tailnet-IP only) → false `ollama_ok=false` in heartbeats.
5. **Reroute recommendation:** consumer-level repoint is moot — the sole consumer is the shim, and con01 ollama is already a defer-tier upstream (but slow: 11.6s/embed on a loaded 8c host). To cut idc02 CPU, demote/drop `100.123.163.11:11434` in the shim drop-in on idc03. Nothing must stay local; watch queue drain (already 2.2-2.8k/4k) and verify no residual nomic caller.

## How to verify
- `ssh idc02 'ss -tn state established | grep 11434'` → only peer 100.102.134.91 (idc03).
- `curl -X POST http://100.123.163.11:11028/v1/vector-stats -d '{}'` on idc02 → queue.depth.
- `curl http://100.102.134.91:11436/health` → upstream win/fail stats.
- Card comms on `idc02-ollama-consumer-attribution` + new card `embed-pool-shim-idc02-upstream-rebalance` (MEM-1880).

lessons:
- idc02 ollama :11434 publishes ONLY on tailnet IP 100.123.163.11 — 127.0.0.1:11434 refuses; scripts probing localhost (ada-nest-heartbeat.sh) false-negative there.
- rootlessport SNATs all container traffic to 10.0.2.100 — ollama journal GIN logs cannot distinguish clients; use `ss` peer IPs for attribution.
- embed-pool-shim :11436 on idc03 is the single funnel for ALL mddb embed traffic (leader/cms/mddb-embed); "who uses ollama" questions reduce to shim upstream membership, not per-consumer config.
- mddb-vector-reindex + embed-probe live on idc03 only; idc02's embed producer is embed-lane-banks.timer (hourly, queue-hi 3000 throttle).
- con01 is itself a loaded host (8c/23G, load ~12) — its ollama defer-tier last_ms ~11.6s; not a fast offload target despite being in the pool.
