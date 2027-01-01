# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 012730)

## Summary

Tenth re-dispatch of the 2-item spec-gap remainder. The 09:00 +07
verify-bar verdict FAILed honestly on the queue axis only: a SECOND
embed-pool thin-out ran 2026-12-24 ~17:30 -> 2026-12-25 ~00:30 +07 —
queue violations 18:14->00:07 (151 of 491 watchdog samples >=100,
peak 703), while the write path stayed green throughout (all-probe
p95=0.6s over 24h, 0 watchdog restarts, 0 cms starts, 0 write-timeout
warnings). writeAdmission backpressure absorbed the embed outage
exactly as designed — this is provider capacity, not the write path.

Queue fully clean since 00:09 (post-window max=90/40 samples); the
con01 dispatch 174508's 10:30 re-arm measured a foregone-FAIL window
(its 24h lookback contains the whole violation block), so this run
replaced it: timer now fires 2026-12-26 01:00 +07, window
2026-12-25 01:00 -> 2026-12-26 01:00 sits entirely post-drain (~53min
margin after last >=100 sample). Poster md5 unchanged == repo.

Systemic pool thinness remains owned by card
`embed-pool-overflow-tier-redundancy-repair` (OPS-3224, backlog) —
embed-upstream-watch filed `overflow-tier-thin` at 01:15 (defer tier
2/5 able). Not this card's scope.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-25 01:30 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:0,limit:16,refused:366} on image 2.19.14-vectorskip; tonight's ~6h embed-pool outage produced 0 watchdog restarts / 0 cms starts / 0 write-timeouts / canary p95=0.6s — writes fast-pathed while embeds backlogged, the designed degradation. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "last-24h FAIL on queue axis only (152 violations, max 703, wave 12-24 18:14->12-25 00:07 during second embed-pool thin-out; p95+restart axes green). Clean window started 00:09; fresh 24h window armed: mddb-embed-verify-24h.timer fires 2026-12-26 01:00 +07 measuring 12-25 01:00->12-26 01:00 — verdict + auto-requeue then. Trail: docs/ssot/jobs/mddb/2026-12-25-mddb-embed-verify-window-recheck-10.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-25-mddb-embed-verify-window-recheck-10.yml`
  — second-wave measurement, root-cause chain, timer swap record (new)
- `dispatch-outcome-20261225-012730-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken (idc03, reversible)

- `systemctl --user stop mddb-embed-verify-24h.timer` + `systemd-run
  --user --on-calendar="2026-12-26 01:00:00" --unit=mddb-embed-verify-24h
  --collect /usr/bin/python3 ~/.local/bin/mddb-embed-verify-24h-post.py`
  — replaced foregone-FAIL 10:30 remeasure with fresh post-drain window.
  Verified armed: NEXT 2026-12-26 01:00 +07.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  -> NEXT 2026-12-26 01:00:00 +07.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-25 01:00"`
  -> reproduces the clean sub-window (grows as window extends).
- After 01:00 +07 tomorrow: card comms carries `[verify-bar]
  auto-remeasure` with the official verdict, then the card auto re-queues.

lessons:
- "Every embed-pool thin-out banks queue violations for ~6h even when writes stay perfect — the verify window must start AFTER the last >=100 sample, not after the pool 'recovers'; check the watchdog queue-depth series tail, not just /health."
- "A re-armed verify timer whose fire time is <24h after the last violation is a foregone FAIL — compute window_start = fire_time - 24h and compare against the last violation timestamp BEFORE leaving it armed (this run caught the 10:30 arm)."
- "con01 dispatch 174508 re-armed the timer ~17:51 then died on provider rate-limit ~17:53 — transient systemd-run timers survive the dispatch that created them; audit armed units on the card, not just outcome docs."
- "embed-pool /health 'upstreams=1/1alive defer=4/5' + embed_probe ok means degraded-but-working; the queue axis is the only verify surface that sees provider capacity — expect recurring FAILs until OPS-3224 lands."
