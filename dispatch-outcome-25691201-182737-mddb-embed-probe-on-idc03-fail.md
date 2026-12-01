# Dispatch outcome — embed-pool cold-start vs mddb embed deadline (idc03)

Card: `embed-pool-cold-start-exceeds-mddb-embed-18087b` (MEM-1576)

## What I found

**The card's thesis is confirmed, with one correction: the deadline is
15s, not "~10s".** mddb embeds every query synchronously under a
hardcoded `context.WithTimeout(15s)` in **7 call sites**
(`vector_handlers.go:221`, `hybrid_search.go:476`, `cross_search.go:135`,
`mcp_direct_search.go:55`, `mcp_direct_advanced.go:382`,
`memory_rag.go:428`, `vector_projection.go:157` in mddb-fork). On
deadline mddb returns HTTP 400 → probe exit 1 → `embed_outage`.

Deadline chain: probe → `:11023/v1/vector-search` → mddb embedCtx **15s**
→ ollama provider → embed-pool-shim `:11436` → raced upstreams. The shim's
`EMBED_POOL_TIMEOUT_S=16` (OPS-1521) is *longer* than mddb's query
budget — correct for the write path (worker ctx 30s, requeue
maxAttempts=50, no doc loss) but query embeds effectively get 15s.

**Live evidence (2026-12-01 ~18:30-19:00 +07):**
- Probe journal (retained window 11-30→12-01): **195 failed runs** = 21
  up→down transitions + 174 consecutive-down runs — sustained multi-hour
  episodes, matching the card's ~198x/7d.
- shim `/health`: primaries now `[omen, con01, idc02]` via unmanaged
  `zzzzzz-omen-down-fallback.conf` (tony-omen GPU dead — OPS-1572, needs
  reboot); kk-mac deferred and dead (4225 consec fails).
- Direct embeds: **con01 27.5s cold** (over deadline solo), **idc02 0.75s
  warm**, omen all-CPU (`size_vram=0`, keep_alive=-1 but GPU dead, load
  ~30).
- Root mechanic: default `OLLAMA_KEEP_ALIVE=5m` on con01/idc02/idc03-local
  guarantees cold loads (14-30s on CPU) after any idle gap; fleet
  congestion windows push even warm CPU embeds past 15s.

**Config drift found:** live `mddb` :11023 runs bge-m3/1024d via shim
(leader migration done 11-28) but `stacks/idc03/mddb/mddb.container` still
declared gemini-embedding-2/768d via :11435 — synced the embedding lines.
(Other live-only env diffs exist: GOMEMLIMIT 3000MiB, FREELIST_SYNC,
LOG_FORMAT, OUTBOUND_ALLOWLIST — flagged, not synced.)

## Verdict on options

- **(a) keep warm — PARTIAL:** omen already pinned but GPU is dead;
  actionable version = `OLLAMA_KEEP_ALIVE=-1` for bge-m3 on con01+idc02
  (warm CPU embeds ~0.75s << 15s; ~1.2-1.8GB RAM each, zero idle CPU).
- **(b) second primary — already live** as today's emergency fallback;
  insufficient alone (con01 27.5s cold). Post-reboot keep CPU upstreams
  deferred, not primary.
- **(c) raise mddb deadline — NOT recommended:** 15s is deliberate and
  uniform across all recall surfaces (the UX bound); needs mddb-fork patch
  + image rebuild + leader/CMS redeploy; adds no capacity.
- **(d) downgrade probe — NOT recommended:** signal is honest (recall
  really fails); outages are sustained, so hysteresis wouldn't cut noise.

**Recommended path:** OPS-1572 omen reboot (already carded) + keepalive=-1
on con01/idc02 + leave deadlines unchanged. Raised as a board request for
Tony's pick since the keepalive change is a prod host edit.

## Changes in this worktree

- `docs/ssot/jobs/mddb/2026-12-01-embed-pool-cold-start-deadline.yml` —
  full evidence + decision record (the deliverable).
- `scripts/ada/embed-probe.py` — fixed `circuits_open` note listing cap
  config ints (free_keys=6, or_daily_cap=5000…) as open circuits on every
  run; now only boolean `*_open` flags. Verified: healthy→`none`,
  or_open→`or_open`.
- `stacks/idc03/mddb/mddb.container` — synced embedding env to live
  (bge-m3/1024d/:11436) so a redeploy can't revert the migration.

## How to verify

- `curl -s http://100.102.134.91:11436/health` on idc03 — upstream stats.
- `journalctl --user -u mddb-embed-probe.service --since "7 days ago"` on
  idc03 — transition lines.
- Job doc has the full deadline-chain citations (mddb-fork line numbers).

lessons:
- mddb's query-embed deadline is a hardcoded 15s in 7 call sites — it is
  the recall UX bound on every search surface, not an oversight.
- embed-pool-shim TIMEOUT_S=16 exceeds mddb's 15s query budget; fine for
  writes (requeue), but query embeds effectively get 15s.
- Default ollama KEEP_ALIVE=5m on CPU upstreams guarantees >15s cold-loads
  after idle — permanent keepalive is the cheap fallback-tier fix.
- gemini-ollama-proxy /health mixes boolean *_open flags with int cap
  values — listing "truthy" keys misreports caps as open circuits.
- Live host env drifts from repo stack files (mddb leader env was stale by
  a whole embedding migration) — sync stack files after live edits.
