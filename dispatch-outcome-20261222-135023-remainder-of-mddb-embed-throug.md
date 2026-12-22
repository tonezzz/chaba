# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 135023)

## Summary

Re-dispatch of the 2-item spec-gap remainder. **Item (3) is confirmed
DONE live** — the write-admission backpressure shipped as
`localhost/mddb:2.19.14-writegate` (2026-12-20) is carried forward in
the currently deployed `2.19.14-vectorskip` image (built on the
writegate line): `/v1/health` reports `writeAdmission{limit:16}` and
the 24h journal shows 78×503 "write admission saturated" fast-fails —
handlers now refuse in ~5s instead of piling up for 39min. The durable
embed queue was explicitly deprioritized in the decision record (park
+ daily vector-reindex is the backstop).

**The verify item was measured over the trailing 24h and FAILS.** Using
the wedge-watchdog's own write-canary journal (659 real `/v1/add`
samples @2min cadence, 2026-12-21 13:50 → 2026-12-22 13:50 ICT):

- `/v1/add` p95 = **10.0s** counting all requests (ok-only p95=3.9s but
  177/659 = 27% of writes failed: 93×10s timeouts, 78×503 refusals,
  6×404 warmup) — bar is <5s.
- Embed queue depth <100 violated for ~6h cumulative: episode 1
  20:50→01:10 (peak ~694), episode 2 ~07:37→~10:30 (peak **994**).
- **2 wedge-watchdog auto-restarts**: Dec 21 23:06 (FALSE POSITIVE —
  killed a live fts-reindex under IO load) and Dec 22 12:18 (real
  wedge: search slots 4/4 saturated + /v1/add 2m20s).
- ~4 more non-watchdog restarts from planned ops (quantization rollout,
  fts purge+compact) plus a full host reboot 09:40 (kernel
  6.8.0-151→155).

Current state since ~12:20 ICT is green (canary 0.0s, queue 0,
writeAdmission idle) — and today's capacity work landed mid-window
(mddb.db 69.4GB→5.9GB, job-runs pruned, embed pool restored to 3 legs,
quantization fleet-wide so restarts no longer rebuild 350k vectors).
The meaningful verify window is a fresh 24h from ~12:20 today; the
remeasure recipe is in the trail doc so the next spec-gap dispatch (or
a human) can close this in ~1min of SSH.

Two follow-up cards filed from live findings: OPS-3017 (watchdog
canary IO-load false-positive — it killed a legitimate reindex) and
OPS-3018 (idc03 zram-swap dead since the 09:40 reboot — kernel
6.8.0-155 lacks the zram module; swap dropped ~12GB→4GB on an
already memory-tight host).

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "decision record docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml chose bounded write admission -> 503+Retry-After; implemented mddb-fork @38e1a9d0 (MEM-2768), deployed 2026-12-20 as 2.19.14-writegate (trail 2026-12-20-writegate-deploy-executed.yml), carried into live 2.19.14-vectorskip; verified live 2026-12-22: /v1/health writeAdmission{inflight:0,limit:16,refused:0} + 78x503 'write admission saturated' refusals in 24h journal"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "measured trailing 24h (trail docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h.yml): p95(all)=10.0s, 27% canary writes failed, queue >100 ~6h peaking 994, 2 watchdog restarts (1 false-positive on fts-reindex, 1 real wedge 12:18). Window polluted by planned ops (quant rollout, purge+compact, host reboot); fresh window from ~12:20 ICT today is the meaningful next check — remeasure_recipe in trail doc"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h.yml` — 24h
  verification trail with method, numbers, remeasure recipe (new)
- `dispatch-outcome-20261222-135023-remainder-of-mddb-embed-throug.md`
  — this doc

## How to verify

- `curl -s http://100.102.134.91:11027/v1/health` → `writeAdmission`
  block present; `curl -s http://100.102.134.91:11027/v1/vector-stats`
  → `queue.depth` ~0.
- Re-run the remeasure recipe in the trail doc against idc03's
  watchdog journal for any 24h window.
- Board: OPS-3017, OPS-3018 filed queued.

lessons:
- "The wedge-watchdog's write-canary journal IS the /v1/add latency timeseries — 2min cadence, real embed-wait included; p95/restart/queue verification needs zero new instrumentation, just journalctl on idc03.
- "Write-admission 503s are the fix working, not a regression — count them as fast-fails (~5s), not handler pileups; ok-only percentiles lie by survivorship, always report fail count alongside p95.
- "Verify windows that contain planned disruptive ops (quantization rollout restarts, fts purge+compact, host reboot) can't prove 'sustained' — measure from the last remediation timestamp, and say so in the trail doc.
- "idc03 kernel upgrades can silently drop modules — zram-swap crash-looped >2900 restarts after the 6.8.0-155 boot because kernel extras weren't installed; swap 12GB->4GB. Check `modinfo <module>` + restart counters after any host reboot.
- "spec-gap chains re-card the same verify item every dispatch until the bar passes — the cheapest close is a trail doc with an exact remeasure recipe, not re-deriving the journal queries.
