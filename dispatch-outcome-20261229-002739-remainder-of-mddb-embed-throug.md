# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 20261229-002739)

## Summary

Fifteenth pass at the 2-item spec-gap remainder, on mn01. This
re-queue did NOT come from a FAIL wake — answer-sweep consumed 3
dead-letter answers at 00:06 (incl. Tony's 2026-12-28 21:02 standing
decision: "Keep gated verify running — capacity is the blocker; daily
10:00 job keeps measuring and self-reports PASS when idc03 recovers").
Ran a fresh `verify-add-bar.py --host idc03 --since "24 hours ago"`
measurement ~9.5h before the armed gated job's next fire (NEXT
2026-12-29 10:00:52 +07, confirmed via list-timers).

Result: **FAIL, same axis split, worse magnitude.** Queue axis PASS
and best-ever (n=634, p50=0, p95=9, max=20, zero >=100 violations);
write axes FAIL (714/716 probes, all-probe p95=10.0s floor, 12 watchdog
restarts = daily cap, 14 cms starts, 226 write-timeout warnings).
Host capacity degraded since the 12-28 measurement: load ~17 on 4
cores (was ~8), swap 4.0G/4.0G exhausted with ~35MB/s thrash, and a new
prime suspect — ollama.service's qwen3:8b llama-server pinned ~100%
CPU for 3h+ (-np 2) plus a second runner ~42%. The watchdog restarted
mddb-cms at 00:21:47 (restarts_today=2); live /v1/health shows
writeAdmission{inflight:16,limit:16,refused:557} re-accruing —
item (3)'s backpressure is live and fast-failing.

Item (3) reconfirmed done. Verify item stays not-done — blocked on
idc03 host capacity, which Tony's standing answer assigns to the
gated job + existing backlog capacity cards. No new board request:
the close-path decision is already made; a duplicate ask is noise.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-29 00:30 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:16,limit:16,refused:557} — counter reset by the watchdog's 00:21:47 restart and already re-accrued 557 refusals in ~10min under saturation; watchdog journal shows fast http=503 ~5.0s 'write admission saturated' canary failures, not blocking handlers. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "fresh measurement 2026-12-29 ~00:30 +07 (trailing 24h, fully post-OPS-3224): FAIL — queue axis PASS (n=634, max=20, best yet) but p95 axis fail (all-probe p95=10.0s, 714/716 probes FAIL, only 2 ok @6.6/7.5s) and restart axis fail (12 watchdog restarts = daily cap; cms_starts=14; 226 write-timeout warnings). Blocker remains idc03 host capacity — now worse: load ~17/4C, swap exhausted, ollama qwen3:8b ~100% CPU 3h+. Per Tony's 12-28 21:02 answer the gated job stays armed (daily 10:00, NEXT today 10:00:52) and self-reports PASS on recovery; capacity remediation sits in backlog cards (hostlogs spec-gap, restart-cadence-evidence). Trail: docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-capacity-degraded.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-capacity-degraded.yml`
  (new) — 15th-pass measurement, axis split, host forensics incl. the
  qwen3:8b suspect, gated-job status.
- `dispatch-outcome-20261229-002739-remainder-of-mddb-embed-throug.md`
  — this doc.

## Live actions taken

- idc03 board-api: `POST /comment` — pickup note on the spec-gap card.
- idc03 read-only via ssh: `verify-add-bar.py` journal measurement,
  `/v1/health`, watchdog `state.json`, `systemctl --user
  list-timers`/`show`, watchdog + mddb-ops journals, `ps`/`free`/
  `vmstat`, per-PID `/proc/<pid>/cgroup`+cmdline, ollama `/api/ps`.
  No service, unit, or data changes.
- No new board request — Tony's 12-28 21:02 answer already decided
  the close path; fresh evidence does not change the blocker.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`
  reproduces the FAIL (queue axis keeps passing; write axes fail
  while the host is saturated).
- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-gated.timer'`
  -> NEXT 2026-12-29 10:00:52 +07; after it fires, card comms carries
  a `[verify-bar] auto-remeasure` verdict from the job itself.
- `curl -s http://100.102.134.91:11027/v1/health | jq .writeAdmission`
  -> live backpressure counters (item 3 evidence).
- `ssh idc03 'cat ~/.local/state/mddb-cms-wedge-watchdog/state.json'`
  -> consecutive_failures / last_ok_at / restarts_today.
- Trail doc: `docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-capacity-degraded.yml`.

lessons:
- "answer-sweep 'consumed dead-letter answers -> queued' can re-dispatch a card whose decision request was already answered — check card comms timestamps before assuming the queue came from a FAIL wake."
- "idc03 capacity keeps degrading between passes: 12-28 load ~8/3.3G swap -> 12-29 load ~17/4.0G swap exhausted; always re-measure host state, don't reuse yesterday's forensics."
- "ollama.service on idc03 can pin a full core for hours on a resident chat model (qwen3:8b -np 2 seen at ~100% CPU 3h+) — check /api/ps + per-PID cgroup before attributing load to mddbd alone."
- "Post-restart refused counter resets make writeAdmission.refused non-comparable across restarts — compare RATE (refusals/min since ExecMainStartTimestamp), not absolute values."
- "verify-add-bar-post.py wake() suppression only fires while a card request is unresolved; once all requests are answered, daily FAILs resume the ~1-dispatch/day requeue — that burn is Tony-accepted, don't 'fix' it unilaterally."
