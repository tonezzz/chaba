# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 25691228-060639)

## Summary

Thirteenth pass at the 2-item spec-gap remainder. The OPS-3224 gate
cleared since the last dispatch (embed-pool-overflow-tier-redundancy-
repair done 2026-12-27 04:23, archived 12-27; >24h settled so the
trailing-24h window is fully post-repair), so this session ran the
verify measurement ~4h before the declared mddb-embed-verify-gated
job's daily 10:00 fire. Result: **FAIL, but the failure moved.** The
queue axis is now green (n=190 samples, p50=0, p95=11, max=25, zero
>=100 violations — was peak 200 before the pool repair), while the
write axes fail hard: 713/716 watchdog canary probes FAIL over the
trailing 24h, all-probe p95=10.0s (FAIL floor), only 3 ok probes all
day (2.6s/6.6s/7.5s), 12 watchdog-issued restarts (daily cap
MDDB_CMS_MAX_RESTARTS_PER_DAY=12 exhausted, cap_notified), 10032
write-timeout warnings in the mddb-cms journal.

Live `/v1/health` on :11027 shows
`writeAdmission{inflight:16,limit:16,refused:7414}` — the writegate
backpressure is deployed and absorbing exactly as designed: canaries
now fail FAST with http=503 in ~5s instead of 10s timeouts, and even
mddb-cms's own embed/FTS stores get 503'd and requeue. Item (3)
reconfirmed done.

Root cause is host capacity, not the embed path: idc03 (4C/16G) runs
three mddbd instances (mddb-cms :11027 ~81% CPU, mddb primary :11023,
mddb-ops :11026 ~66% CPU / 298 CPU-min since yesterday) plus jev serve
(~43%), doc-archive, netdata, tailscaled — load ~9.5-10, ~85% CPU busy,
3.3G/4G swap used, ~500MB/s write IO. mddb-ops' journal is a
continuous "TTL cleanup expired" stream draining the known host-logs
expired backlog (~626k docs, carded as
ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222 and its
spec-gap remainder, both backlog). This is the idc03-capacity
decision flagged since the parent's 12-20 request; OPS-3224 repaired
only the embed-pool axis.

Escalated to Tony via board request
(ops-3224-gate-cleared-done-12-27-04-23-...-aeb9ee): keep the gated
verify running (recommended — self-reports PASS on recovery) vs amend
the bar vs close on deployed evidence. Until then each daily FAIL
re-queues the card (~1 dispatch/day burn) — same recursion the gating
was built to avoid, one level up.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-28 06:07 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:16,limit:16,refused:7414} on the writegate image — refused counter re-accrued to 7414 in ~80min post-04:48-restart under real saturation; journal shows fast 503+Retry-After refusals replacing 39-min blocking handlers. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "measured FAIL 2026-12-28 ~06:07 +07 on trailing-24h fully post-OPS-3224: queue axis PASS (max 25) but p95 axis fail (all-probe p95=10.0s, 713/716 probes FAIL) and restart axis fail (12 watchdog restarts = daily cap). Blocker is idc03 host capacity (3x mddbd + jev + 3.3G swap on 4C/16G, mddb-ops host-logs TTL churn) — a pending Tony decision, not an embed-path regression. Escalated via board request; gated job mddb-embed-verify-gated stays armed daily 10:00 and will re-measure. Trail: docs/ssot/jobs/mddb/2026-12-28-mddb-embed-verify-post-gate-fail-capacity.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-28-mddb-embed-verify-post-gate-fail-capacity.yml`
  (new) — first post-gate measurement, axis split (queue fixed /
  writes capacity-bound), host forensics, escalation record
- `dispatch-outcome-25691228-060639-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken

- idc03 board-api: `POST /comment` — [verify-bar] verdict + diagnosis
  on the spec-gap card.
- idc03 board-api: `POST /request` — close-path decision for Tony
  (keep gated verify / amend bar / close on evidence; recommended:
  keep gated verify).
- Read-only on idc03: journalctl (watchdog/cms/ops/mddb units),
  /v1/health, watchdog state.json, top/vmstat//proc cgroup mapping.
  No service, unit, or data changes.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`
  reproduces the FAIL (queue axis will keep passing; write axes fail
  while the host is saturated).
- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-gated.timer'`
  -> NEXT 2026-12-28 10:04:58 +07; after it fires, card comms carries
  a `[verify-bar] auto-remeasure` verdict from the job itself.
- `curl -s http://100.102.134.91:11027/v1/health | jq .writeAdmission`
  -> inflight/refused live counters.
- Card comms + open request
  `ops-3224-gate-cleared-done-12-27-04-23-...-aeb9ee` carry the
  decision ask.

lessons:
- "When a gated verify's gate card clears, run the measurement immediately — the trailing-24h window is already fully post-repair and the daily job's next fire may be hours away; don't leave a known-FAIL window unmeasured."
- "A spec-gap verify can FAIL on a DIFFERENT axis than the one the gate card fixed — OPS-3224 repaired the embed pool (queue max 25) but the write path is bound by host CPU/swap saturation; read all three axes separately before declaring the repair failed."
- "writeAdmission 503s hit mddb-cms's OWN embed/FTS store path too — 'failed to store embedding ... write admission saturated' in the journal means internal writes are being refused and requeued, not just external /v1/add callers."
- "The watchdog canary FAIL mode changed post-writegate: saturation now surfaces as fast http=503 ~5s instead of curl rc=28 10s timeouts — verify-add-bar counts both as FAIL but the journal signature differs."
- "idc03 saturation forensics shortcut: three mddbd units (mddb/mddb-cms/mddb-ops) + jev + doc-archive on 4C/16G — map PIDs via /proc/<pid>/cgroup app.slice unit names; mddb-ops 'TTL cleanup expired' log spam = the carded host-logs backlog drain."
