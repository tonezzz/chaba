# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 20261229-144537)

## Summary

Sixteenth pass at the 2-item spec-gap remainder, on idc02. Re-queue
source: answer-sweep consumed 3 dead-letter answers at 00:06 (incl.
Tony's 2026-12-28 21:02 standing decision: "Keep gated verify running —
capacity is the blocker; daily 10:00 job keeps measuring and
self-reports PASS when idc03 recovers"). Ran a fresh
`verify-add-bar.py --host idc03 --since "24 hours ago"` measurement at
~14:50 +07 plus live idc03 probes.

Result: **FAIL on all three axes — but every failure marker is now
historical.** Today's incident card
`mddb-cms-wedge-2026-12-29-backlog-full-s-dce1de` documents the root
cause (mddb.db ~104.5GB -> write demand ~166-177/min vs bbolt
~94-108/min -> restart-catch-up death spiral) and the structural fix
deployed ~10:40 ICT: emergency compaction cms 104.5GB->4.9GB (95.3%
reclaim) + ops 28.5->4.3GB (MEM-3610), memory envelope
GOMEMLIMIT 1500->2600MiB/cgroup 2048->3072M (PR #489), on top of last
night's embed-shim hot-requeue fix. Since the 10:31:07 post-compact
service start: **89/89 canary probes OK at 0.0s, writeAdmission
{inflight:0,limit:16,refused:0} — zero refusals in 4.3h**, host load
2.39 (was ~17), queue depth <=19 since 13:27. The queue axis broke
PASS today for the first time since OPS-3224 (36 samples >=100, peak
191, all inside 11:30-12:29 post-compact embed catch-up, dropped=0).

Item (3) reconfirmed done. Verify item stays not-done — the trailing
window still contains pre-fix chaos; earliest plausible PASS is the
12-31 10:00 gated run (window fully post-fix) if the host holds
clean. Tomorrow's 12-30 10:00 run will still FAIL on today's residue.
No new board request: close-path decision already made; the burn-loop
behaviour is recorded as Tony-accepted in the prior pass's lessons.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-29 14:50 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:0,limit:16,refused:0} — 4.3h since the 10:31:07 post-compact start with ZERO admission refusals (was refused=7414 under saturation on 12-28). Fast-503 backpressure verified under real saturation across prior passes; embed spill held through today's queue=191 episode with dropped=0. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml + today's 2026-12-29-mddb-embed-verify-fail-post-compact-window.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "fresh measurement 2026-12-29 ~14:50 +07 (trailing 24h): FAIL all 3 axes — but all failures pre-date the 10:40 structural fix. p95 axis: 582/709 probes FAIL, all-probe p95=10.0s; ok probes bimodal at 0.0s (89/89 OK since 10:31). Queue axis: 36 violations >=100, ALL inside 11:30-12:29 post-compact embed catch-up (peak 191, dropped=0), clean since 12:29. Restart axis: 12 watchdog restarts = daily cap, all before ~10:31; zero since. Blocker resolved in principle by today's compaction+memory-envelope fix stack — gated job mddb-embed-verify-gated.timer armed (NEXT 2026-12-30 10:01:04 +07) self-reports; earliest plausible PASS 12-31 10:00 if clean. Trail: docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-post-compact-window.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-post-compact-window.yml`
  (new) — 16th-pass measurement, clean-since markers, fix-stack
  linkage, earliest-PASS analysis, DB-regrowth risk.
- `dispatch-outcome-20261229-144537-remainder-of-mddb-embed-throug.md`
  — this doc.

## Live actions taken

- idc03 board-api: `POST /comment` — pickup note on the spec-gap card.
- idc03 read-only via ssh: `verify-add-bar.py` journal measurement,
  `/v1/health` on :11027, `systemctl --user show/list-timers`,
  watchdog journal probe/queue/restart greps, watchdog `state.json`,
  `uptime`/`free`. Board-api `/card` reads on idc03 for the incident
  card + OPS-3224 + shim-budget card. No service, unit, or data
  changes.
- No new board request — Tony's 12-28 21:02 answer already decided
  the close path; fresh evidence does not change the blocker (the
  blocker itself was fixed today — the verify just needs a clean
  24h window).

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`
  reproduces the FAIL (window still contains today's incident).
- `ssh idc03 'journalctl --user -u mddb-cms-wedge-watchdog.service --since "4 hours ago" | grep "/v1/add ->"'`
  -> all `ok http=200 0.0s` since 10:31.
- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-gated.timer'`
  -> NEXT 2026-12-30 10:01:04 +07; each fire posts a `[verify-bar]`
  verdict to the card.
- `curl -s http://100.102.134.91:11027/v1/health | jq .writeAdmission`
  -> {inflight:0, limit:16, refused:0} post-compact.
- Trail doc: `docs/ssot/jobs/mddb/2026-12-29-mddb-embed-verify-fail-post-compact-window.yml`.
- Incident/fix evidence: card `mddb-cms-wedge-2026-12-29-backlog-full-s-dce1de`
  comms (compaction 104.5->4.9GB, memory envelope PR #489, MEM-3610).

lessons:
- "Trailing-24h verify bars lag fixes by up to 48h: today's FAIL is entirely pre-10:40-fix residue — always split 'window fails' from 'system currently fails' via clean-since markers (last probe FAIL, last queue>=100, last restart) before declaring the blocker unchanged."
- "Post-compaction embed catch-up can spike the queue axis (191 peak, ~1h) even while canary probes stay 0.0s — queue depth and write latency decouple; dropped=0 means spill absorbed it."
- "mddb.db grew 5.93GB->104.5GB in 7 days (~14GB/day, job-runs collection dominant) — compaction treats the symptom; the regrowth loop (mddb-cms-db-bloat-write-wedge-loop card) determines whether the wedge recurs."
- "Watchdog state.json last_queue + journal queue-depth greps give the exact violation window cheaply — no need to parse the full verify JSON for timing."
