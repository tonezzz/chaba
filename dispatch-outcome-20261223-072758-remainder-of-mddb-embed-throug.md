# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 072758)

## Summary

Eighth re-dispatch of the 2-item spec-gap remainder; this run caught the
first real regression in the verify window: the embed queue exceeded 100
for ~2h overnight (max 733, ~760 at check) because the embed-pool's
upstream capacity collapsed — tony-omen dead-for-embeds ~10h, the
tony-dell ssh tunnel silently broken all night, kk-mac 503, nest-bridge
workerless; only idc02+con01 carried embeds at 11-24s each. The write
path stayed healthy throughout (canary all-probe p95=0.1s, 0 watchdog
restarts, 0 cms starts, 0 write-timeouts) — item (3)'s backpressure is
doing its job; the failure is purely the queue-depth axis.

Two live remediations deployed this run: restarted
`embed-pool-shim.service` on idc03 to activate the same-day park-mark
recovery fix (9aeb6b1f24a — the running process predated the commit by
~6min), and restarted `tonydell-ollama-tunnel.service` to revive the
stale forward (version probe 000 -> 200/15ms). Post-restart drain is
~7 embeds/min (idc02+con01 winning) but arrivals match it — backlog
persists at ~750/4000, dropped=0.

The 13:00 +07 `mddb-embed-verify-24h.timer` (still armed, poster md5
verified == repo) will post the official FAIL verdict and re-queue the
card; an honest PASS now requires a fresh clean 24h window after the
backlog drains below 100 and stays there.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-23 07:40 +07: writeAdmission backpressure active on localhost/mddb:2.19.14-vectorskip; tonight's embed-provider outage produced 0 watchdog restarts / 0 cms starts / canary p95=0.1s — writes fast-pathed while embeds backlogged, exactly the designed degradation. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "measured 2026-12-23 07:40 +07 over window 2026-12-22 12:20->07:40: p95 axis PASS (573 probes, all-p95=0.1s), zero-restart axis PASS (0 watchdog restarts, 0 cms starts), queue axis FAIL (62 violations >=100, max 733, ~2h+ sustained backlog from ~05:42, still ~750 at check). Root cause = embed-pool upstream outage not write path; remediations deployed (shim recovery-probe fix activated via restart, dell tunnel revived). 13:00 timer posts official verdict; clean re-window needed after drain. Trail: docs/ssot/jobs/mddb/2026-12-23-mddb-embed-verify-window-recheck-8.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-23-mddb-embed-verify-window-recheck-8.yml`
  — this dispatch's measurement, root-cause chain, and remediation record (new)
- `dispatch-outcome-20261223-072758-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken (idc03, reversible)

- `systemctl --user restart embed-pool-shim.service` (07:30:43) — loaded
  merged fix 9aeb6b1f24a; verified via /health probe_* fields.
- `systemctl --user restart tonydell-ollama-tunnel.service` (07:33) —
  revived stale ssh forward; :11446 /api/version 000 -> 200.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-22 12:20"`
  → reproduces the FAIL-on-queue-axis measurement above.
- `ssh idc03 'curl -s http://100.102.134.91:11436/health'` →
  probe_interval_s=30 present (fix live); per-upstream wins/fails.
- `ssh idc03 'journalctl --user -u mddb-cms-wedge-watchdog.service -o short-iso | grep "queue depth" | tail'`
  → current embed queue depth vs 4000 cap.
- After 13:00 +07: card comms carries `[verify-bar] auto-remeasure`
  with the official verdict, then the card is auto re-queued.

lessons:
- "embed-pool-shim park marks (dead_until/slow_until) only cleared by winning a race — a merged fix does nothing until the service restarts; check ActiveEnterTimestamp vs commit time before assuming a fix is live."
- "tonydell-ollama-tunnel can stay 'active' for ~20h while every forwarded connect fails ('open failed') — ssh keepalives don't prove the forward works; probe through the tunnel, not just is-active."
- "Embed queue depth counts pending CHUNKS not docs — ada-cms-pages pages chunk at 1500 chars so one bulk page update enqueues dozens of jobs; a ~760-deep queue can be ~100-200 docs."
- "When the embed provider pool collapses, mddb-cms degrades gracefully post-writegate: writes stay fast (canary p95 0.1s) while embeds requeue to maxAttempts=50 — the queue-depth axis is the ONLY spec surface that sees provider outages."
- "systemd Environment= lines: a drop-in's EMBED_POOL_UPSTREAMS overrides the base unit's — `systemctl --user cat` shows both; trust /health `upstreams`/`defer_upstreams` for the effective pool."
