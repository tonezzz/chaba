# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 25691226-005808)

## Summary

Twelfth pass at the 2-item spec-gap remainder. Three findings changed
the state of play: (1) the verify window armed by recheck-11 was
already foregone-FAIL on all three axes — 26 queue-depth samples
>=100 (peak 200; post-restart catch-up burst 20:08->21:04 plus a
23:45 blip), all-probe p95=5.5s, and one genuine watchdog restart at
19:54; (2) the transient `mddb-embed-verify-24h.timer` itself was
DEAD — `user@1000.service` on idc03 restarted 2026-12-25 19:19:48 +07
(bouncing every user service incl. mddb-cms, ExecMainStart 19:54:56),
and transient units do not survive a user-manager restart; (3)
Tony's 12-25 11:15 answer ("OPS-3224 first — lift hold, dispatch pool
repair, then re-arm verify") had been recorded but never executed —
OPS-3224 sat `backlog/idle` behind the stale 12-24 hygiene-sweep hold.

Executed the answer: `POST /action do=queue` on
embed-pool-overflow-tier-redundancy-repair -> "queued — kanban-dispatch
will claim it". Then replaced the fragile transient re-arm loop (11
dispatches of foregone-FAIL re-arms + now a silent-death mode) with a
declared persistent job `mddb-embed-verify-gated` (ssot.jobs.yml,
daily 10:00 +07, `Persistent=true`) driving new script
`scripts/mddb/embed-verify-gated-post.py`: it measures the trailing
24h via verify-add-bar-post.py ONLY after the gate card reaches
column=done and settles 24h (window fully post-repair), re-arms a
date-suffixed transient daily while gated (cap 14, then measures
anyway), hands off cleanly once the persistent unit owns cadence, and
exits silently once the spec-gap card is done. Rendered + installed
on idc03 (`~/.config/systemd/user/`, enable --now, NEXT
2026-12-26 10:03:09 +07 verified); a transient bootstrap
(`mddb-embed-verify-24h`, ~/.local/bin copy) covers today 10:00 and
self-terminates on first fire since the persistent unit is active.
Item (3) reconfirmed done: `writeAdmission{inflight:1,limit:16,
refused:5}` live on :11027.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-26 01:05 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:1,limit:16,refused:5} on the writegate image — refused counter reset by the 19:54 restart, re-accruing under load. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "bar not yet provable — every 24h window contains embed-pool-thin bursts (queue axis = OPS-3224 capacity, not the write path). Per Tony's 12-25 answer the verify is now GATED on OPS-3224: queued for dispatch this session, declared persistent job mddb-embed-verify-gated installed on idc03 (daily 10:00, Persistent=true) measures trailing-24h only after OPS-3224 done+24h settle, posts verdict + requeues card. Mechanism durable (survives user-manager restarts that killed the transient timer); measurement pending the gate by design. Trail: docs/ssot/jobs/mddb/2026-12-26-mddb-embed-verify-gated-job.yml"

## Files changed

- `scripts/mddb/embed-verify-gated-post.py` (new) — OPS-3224-gated
  verify-bar re-measure; transient re-arm bootstrap + persistent-job
  mode + arm cap + target-done silence
- `docs/ssot/infrastructure/ssot.jobs.yml` — declared job
  `mddb-embed-verify-gated` on idc03 (daily 10:00 +07, persistent)
- `systemd/generated/idc03/mddb-embed-verify-gated.{service,timer}`
  (new, rendered via scripts/render-jobs.py --host idc03 --ids
  mddb-embed-verify-gated)
- `docs/ssot/jobs/mddb/2026-12-26-mddb-embed-verify-gated-job.yml`
  (new) — full trail: window autopsy, timer-death forensics, OPS-3224
  queueing, install evidence, risks
- `dispatch-outcome-25691226-005808-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken

- idc03 board-api: `POST /action {id: embed-pool-overflow-tier-
  redundancy-repair, do: queue}` -> queued (hold lifted per Tony's
  recorded answer; reversible via do=hold).
- idc03: `scp scripts/mddb/embed-verify-gated-post.py ->
  ~/.local/bin/` (bootstrap copy, md5 dacc6605... == repo).
- idc03: `scp systemd/generated/idc03/mddb-embed-verify-gated.{service,
  timer} -> ~/.config/systemd/user/` + `daemon-reload` +
  `enable --now mddb-embed-verify-gated.timer` — NEXT
  2026-12-26 10:03:09 +07 verified via list-timers.
- idc03: `systemd-run --user --on-calendar="2026-12-26 10:00:00"
  --unit=mddb-embed-verify-24h --collect python3
  ~/.local/bin/embed-verify-gated-post.py` — transient bootstrap,
  self-terminating (persistent unit active -> no re-arm).
- Verified on idc03: gate_verdict() reports closed (OPS-3224
  column=backlog->queued, not done); persistent-handoff path returns
  rc=0 with "cadence handed off"; script py_compile clean.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-gated.timer
  mddb-embed-verify-24h.timer'` -> persistent NEXT 2026-12-26 10:03,
  transient NEXT 10:00.
- `ssh idc03 'journalctl --user -u mddb-embed-verify-gated.service
  --since today'` after 10:03 -> gate-closed log line (expected while
  OPS-3224 open); after OPS-3224 done+24h -> [verify-bar] comment lands
  on the spec-gap card via verify-add-bar-post.py.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24
  hours ago"` reproduces the current FAIL state (queue axis).
- OPS-3224 progress: `curl -s
  "https://idc03.taila0626a.ts.net:10000/card/embed-pool-overflow-tier-redundancy-repair"`
  -> action.status should move queued->running->done.

lessons:
- "Transient systemd-run --user timers die silently on user-manager restarts (idc03 user@1000 bounced 2026-12-25 19:19, killing the armed verify timer with zero log) — time-gated verify loops need a declared ssot.jobs.yml persistent unit, not systemd-run."
- "systemd-run --on-calendar re-arm inside a fired transient service fails 'unit already loaded' (--collect GCs only after the service exits) — use date-suffixed unit names for self-re-arming transient chains."
- "The verify bar's queue axis tracks embed-pool provider capacity (OPS-3224), not the write path — measuring while the repair card is open banks foregone-FAIL bursts; gate the measurement on the repair card's done+settle instead of re-arming blind."
- "Answered board requests are not self-executing — chaba logged 'answer recorded but no active action' for ~14h until this dispatch ran do=queue on OPS-3224; sweep should triage answered requests on blocked cards."
- "A card.updated-based settle gate on the repair card is a cheap proxy for 'window fully post-repair' — bumped by any late comm, errs conservative (waits longer), never early."
