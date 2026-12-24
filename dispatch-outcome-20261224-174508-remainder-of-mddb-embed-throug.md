# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 174508)

## Summary

Tenth re-dispatch of the 2-item spec-gap remainder. The armed
`mddb-embed-verify-24h.timer` fired at 09:00 +07 and posted the
first official verdict: **FAIL on the queue-depth axis only**
(max=577, p95=364 over 2026-12-23 09:00 -> 2026-12-24 09:00); the
/v1/add p95 (0.2s) and zero-watchdog-restart axes passed. Queue
series anatomy (976 watchdog samples): one sustained backlog
12-23 15:13->21:03 (peak 577) during a multi-leg embed-pool outage
(embed-probe: shim upstreams 0/1alive, defer 2/5, probes 12-16s),
plus four brief self-draining spikes (00:00 peak 313, 05:44=107,
09:14=102, 09:30=106). Clean since 09:32 — the 09:35->17:55
sub-window measures PASS on all axes (246 probes, all-p95=0.4s,
queue max=88/p95=67/0 violations, 0 watchdog restarts, 0 cms
starts, 0 write-timeouts).

**Item (3) — done, reconfirmed live** (~17:50 +07): mddb-cms runs
`localhost/mddb:2.19.14-vectorskip`; /v1/health shows
`writeAdmission{inflight:0, limit:16, refused:366}` +
`vectorIndexCheckpoints{fromDisk:19, partial:0, rebuilt:0}`;
`MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` active. refused=366
cumulative proves admission control engages under saturation.
Decision+deploy trail:
`docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml`
+ `2026-12-20-writegate-deploy-executed.yml`.

**Verify item — partial.** Official FAIL on record (queue axis);
root cause is embed-pool provider capacity, not the mddb-cms write
path — writes stayed fast (canary p95 0.2s) and zero restarts
throughout every backlog. The systemic fix is already carded +
queued: `embed-pool-overflow-tier-redundancy-repair` (OPS-3224,
high priority, filed today 16:10 — only 1 overflow upstream
able-but-slow; kk-mac 503, nest-bridge workerless, tony-dell ~61%
lifetime fail, con01 capacity record 56h stale).

**Window reset this run.** Re-armed
`mddb-embed-verify-24h.timer` for **2026-12-25 10:30 +07**
(window 10:30->10:30) — ~1h margin after the last violation
(09:30 today); a 09:xx fire would have re-included the 09:14/09:30
spikes = foregone FAIL (same trap as recheck-9). Verified armed:
NEXT 2026-12-25 10:30 +07, ExecStart poster md5
105ef04e87f402efd25153ff108a66c6 == repo.

**Loop-policy request raised.** This is the ~10th dispatch on the
same 2 items; the queue axis now measures embed-provider fleet
health (separately carded). Posted a board request asking Tony
whether to keep daily re-windowing, amend the bar
(p95/drain-bound), or sequence behind the pool-repair card —
options + recommendation on the card. The armed timer keeps
measuring regardless.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-24 ~17:50 +07: writeAdmission{inflight:0,limit:16,refused:366} on localhost/mddb:2.19.14-vectorskip; durable-queue alternative assessed+deprioritized in decision doc (vector-reindex job is the durability backstop); refused counter proves engagement under saturation. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "official 09:00 verdict FAIL on queue axis only (max=577 p95=364; p95_add=0.2s PASS; 0 watchdog restarts PASS) — violations = embed-pool outage 12-23 15:13->21:03 + 4 brief spikes, writes unaffected throughout. Clean sub-window 09:35->17:55 PASS all axes (246 probes all-p95=0.4s, queue max=88, 0 restarts). Fresh 24h window armed: mddb-embed-verify-24h.timer fires 2026-12-25 10:30 +07 measuring 10:30->10:30 — verdict + auto-requeue then. Loop-policy request raised on card (keep re-windowing vs amend bar vs sequence behind embed-pool-overflow-tier-redundancy-repair). Trail: docs/ssot/jobs/mddb/2026-12-24-mddb-embed-verify-window-recheck-10.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-24-mddb-embed-verify-window-recheck-10.yml`
  — violation anatomy, clean-window measurement, timer swap record,
  pool state, loop-policy risk (new)
- `dispatch-outcome-20261224-174508-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken (idc03, reversible)

- `systemd-run --user --on-calendar="2026-12-25 10:30:00"
  --unit=mddb-embed-verify-24h --collect /usr/bin/python3
  ~/.local/bin/mddb-embed-verify-24h-post.py` — re-armed the
  transient verify timer for a fresh post-violation window
  (previous arm consumed by the 09:00 FAIL firing).

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  -> NEXT 2026-12-25 10:30:00 +07.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-24 09:35"`
  -> reproduces the clean sub-window PASS above (grows as window extends).
- After 10:30 +07 tomorrow: card comms carries `[verify-bar]
  auto-remeasure` with the official verdict, then the card auto re-queues.
- Queue series: `ssh idc03 'journalctl --user -u
  mddb-cms-wedge-watchdog.service --since "2026-12-24 09:00" | grep
  "queue depth"'` — last violation sample 09:30 depth=106, clean since.

lessons:
- "verify-add-bar-post.py measures '--since 24 hours ago' at FIRE time — the arm's OnCalendar minus 24h is the window's left edge; a fire time inside a known violation burst re-banks a foregone FAIL (09:00 fire re-included the 09:14/09:30 spikes this time — needed >09:32 next day)."
- "Post-writegate, the queue-depth axis measures embed-PROVIDER capacity, not mddb-cms health — writes fast-fail (canary p95 0.2s, 0 restarts) while embeds backlog for hours; attribute queue violations via embed-probe 'shim upstreams=N/1alive defer=N/5' before treating them as cms regressions."
- "Transient systemd-run --user timers self-delete (--collect) after firing — list-timers showing nothing means the arm was consumed, not lost; re-arm with the next clean-window fire time."
- "Brief queue spikes (single 2-min samples at 102-107) self-drain in <30min during batch windows — under the strict every-sample <100 reading they still FAIL the bar; the bar can't distinguish a 6h outage from a 4-min blip."
