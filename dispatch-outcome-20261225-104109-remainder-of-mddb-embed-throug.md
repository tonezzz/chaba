# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 104109)

## Summary

Eleventh re-dispatch of the 2-item spec-gap remainder. The verify
window armed by recheck-10 (fire 2026-12-26 01:00 +07, measuring
2026-12-25 01:00 -> 12-26 01:00) was already foregone-FAIL: a third
mini-wave banked 19 queue-depth samples >=100 inside it (bursts
03:46->04:04 peak 141, 06:45->06:57 peak 116, 08:45->08:58 peak 112)
PLUS one genuine wedge-watchdog restart at 04:16 — canary /v1/add
10s timeouts at 04:12/04:14 with queue depth=0 (write-path stall, not
embed backlog), restart ok, post-restart catch-up storm saturated
writeAdmission 16/16 with embed 504s until the pool recovered. Write
path stayed green overall: all-probe p95=2.2s over the elapsed ~9.7h,
0 write-timeout warnings. Queue clean since 08:58 (max 87 since 09:00).
Re-armed the transient verify timer to fire 2026-12-26 10:00 +07 —
window 12-25 10:00 -> 12-26 10:00 starts ~62min after the last >=100
sample. Item (3) reconfirmed done: writeAdmission{inflight:0,
limit:16,refused:71} live on :11027 (counter reset by the 04:16
restart; was 366 pre-restart). Because the queue axis tracks embed-pool
provider capacity — not the write path this card fixed — and
OPS-3224 (the systemic owner) sits on a hold whose cited overlaps have
all since closed, I raised a board request to Tony: OPS-3224 first
(recommended) vs keep looping vs amend the bar vs close on write-path
evidence.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-25 10:45 +07: /v1/health on 100.102.134.91:11027 shows writeAdmission{inflight:0,limit:16,refused:71} on the writegate image; the 04:16 restart's catch-up storm produced journaled 'write admission saturated: 16 writes in flight' 503s — backpressure engaging exactly as designed under real load. Trail: docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "armed window foregone-FAIL before firing: 19 queue>=100 samples (peak 141) + 1 watchdog restart (04:16) banked in 12-25 01:00->12-26 01:00 window; p95 axis green (2.2s). Re-armed fresh window 12-25 10:00->12-26 10:00 +07 (fire 10:00 tomorrow); burst cadence ~2-3h while pool thin makes PASS unlikely until OPS-3224 lands — escalated to Tony via board request. Trail: docs/ssot/jobs/mddb/2026-12-25-mddb-embed-verify-window-recheck-11.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-25-mddb-embed-verify-window-recheck-11.yml`
  — eleventh-wave measurement, 04:16 restart anatomy, timer swap
  record, OPS-3224 escalation (new)
- `dispatch-outcome-20261225-104109-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken (idc03, reversible)

- `systemctl --user stop mddb-embed-verify-24h.timer` + `systemd-run
  --user --on-calendar="2026-12-26 10:00:00" --unit=mddb-embed-verify-24h
  --collect /usr/bin/python3 ~/.local/bin/mddb-embed-verify-24h-post.py`
  — replaced foregone-FAIL 01:00 fire (window contained 19 banked
  queue violations + the 04:16 restart) with a window starting ~62min
  after the last >=100 sample. Verified armed: NEXT 2026-12-26 10:00
  +07. Poster md5 unchanged == repo (105ef04e87f402efd25153ff108a66c6).
- Board request raised on the card (verify-item-has-consumed-11-dispatches-...-159ed7)
  asking Tony to pick the close path; recommended OPS-3224-first.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  -> NEXT 2026-12-26 10:00:00 +07.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-25 10:00"`
  -> reproduces the clean sub-window (grows as window extends).
- Card comms carries the `[verify-bar] auto-remeasure` verdict after
  the 10:00 +07 fire tomorrow, then the card auto re-queues — unless
  Tony answers the request first.
- 04:16 restart evidence: `ssh idc03 'journalctl --user -u
  mddb-cms-wedge-watchdog.service --since "2026-12-25 04:10" --until
  "2026-12-25 04:20"'` shows canary FAILs + `restart mddb-cms.service:
  restart ok`.

lessons:
- "A queue>=100 burst with canary timeouts at queue depth=0 is a WRITE-path stall, not embed backlog — check /v1/add FAIL lines' queue depth before attributing a wedge to the embed pool."
- "Post-restart catch-up storms re-saturate writeAdmission (16/16) and re-trigger embed 504s for ~10min — expect elevated queue right after any watchdog restart; the 'clean since' timestamp must be after the LAST violation, and restarts count separately on their own axis."
- "The strict every-sample<100 queue axis fails on ~15-20min self-draining bursts that never hurt writes (p95 stayed 2.2s) — after ~11 dispatches the honest move is a board request on bar-vs-root-cause, not another silent re-arm."
- "OPS-3224's hold rationale ('overlaps queued repair work') went stale within hours — all five cited cards closed by 12-24; re-check hold justifications before treating a backlog card as blocked."
- "verify-add-bar FAIL probes count as 10.0s floor yet p95 can still pass at 2.2s with 2% fail fraction — read all three axes separately; queue+restart can fail while p95 stays green."
