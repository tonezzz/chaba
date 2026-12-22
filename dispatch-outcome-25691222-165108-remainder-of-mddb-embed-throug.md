# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 165108, attempt 2)

## Summary

Fourth re-dispatch of the 2-item spec-gap remainder; this run recovered
the previous attempt's lost work. Dispatch 145427 (idc02) exited cleanly
but its checkpoint `git commit` failed, leaving 2 dirty files — merge-sweep
counted it unverified. Its real deliverable survived only as the deployed
`~/.local/bin/mddb-embed-verify-24h-post.py` on idc03: a fix without which
tomorrow's armed auto-remeasure would have **lost the verdict** — the
script posted `from=mddb-verify-timer`, which board-api's ACTORS gate
(`{devin,ada,chaba,tony}`) rejects. The deployed copy posts `from=chaba`
and adds a `/action do=queue` wake so the verdict re-arms the card and a
dispatch gets claimed to declare spec_coverage — no human re-queue needed.
This dispatch pulled that copy verbatim into `scripts/mddb/verify-add-bar-post.py`
(byte-identical to what the timer runs), updated the auto-remeasure trail
doc, and re-measured the verify window.

**Item (3) — done, reconfirmed live** (~16:55 +07): `/v1/health` on
`2.19.14-vectorskip` shows `writeAdmission{inflight:0, limit:16,
refused:0}`; zero write-timeout warnings and zero watchdog restarts since
the 12:18 wedge-restart. (0x503 refusals in-window — no write pressure to
refuse; the path is armed, exercised earlier today: thousands of fast-fails
in the prior 24h.)

**Verify item — partial, all axes green at ~4.5h/24h.** Window
2026-12-22 12:20→16:55 +07 via `verify-add-bar.py --host idc03 --since
"2026-12-22 12:20"`: 137 canary probes (136 ok / 1 fail — the fail is the
12:18 wedge-episode probe caught by the journal boundary), all-probe
p95=0.0s, queue depth p50=1/p95=47/max=76 (0 violations ≥100), 0 watchdog
restarts, 0 cms starts. Cannot honestly declare the 24h bar before
~12:20 2026-12-23. The transient timer `mddb-embed-verify-24h.timer` is
confirmed still armed on idc03 for **2026-12-23 13:00:00 +07** and now
carries the fixed poster (comment + auto re-queue).

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-22 16:55 +07: /v1/health writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; decision+impl+deploy trail docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "window 2026-12-22 12:20->16:55 +07 measured PASS (137 probes, all-p95=0.0s, queue max=76, 0 watchdog restarts) but only ~4.5h of required 24h elapsed — earliest honest close ~12:20 2026-12-23. Auto-remeasure armed: mddb-embed-verify-24h.timer on idc03 fires 2026-12-23 13:00 +07, posts verdict + re-queues card. Trail: docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck.yml"

## Files changed

- `scripts/mddb/verify-add-bar-post.py` — recovered dispatch-145427's
  uncommitted fix: `from=chaba` (ACTORS gate) + `wake()` re-queue via
  `/action do=queue`; now byte-identical to the deployed copy the armed
  timer executes
- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h-auto-remeasure.yml`
  — mechanism/deployed_copy/limits sections updated for the actor fix,
  the wake verb, and the recovery provenance
- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck.yml`
  — this dispatch's measurement + recovery trail (new)
- `dispatch-outcome-25691222-165108-remainder-of-mddb-embed-throug.md`
  — this doc

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  → NEXT 2026-12-23 13:00:00 +07.
- `ssh idc03 'md5sum ~/.local/bin/mddb-embed-verify-24h-post.py'` vs repo
  copy — identical after this merge + repo-sync.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-22 12:20"`
  → reprints the partial-window PASS above.
- After the timer fires: card comms carries `[verify-bar]
  auto-remeasure` with VERDICT=PASS|FAIL, then the card is auto re-queued
  for the declare-done dispatch.

lessons:
- "Dispatch checkpoint commits can fail silently after exit=0 — a 'finished (ok)' runner line does NOT mean the work merged; always check `git log origin/master --grep=<task>` or the card's merge-sweep comms before assuming a prior dispatch's files landed."
- "Uncommitted dispatch work can survive in deployed copies (~/.local/bin, live configs) even when the worktree is GC'd dirty — diff deployed artifacts against repo before re-doing work; here the timer payload held the only copy of a verdict-losing bug fix."
- "board-api ACTORS={devin,ada,chaba,tony} rejects custom 'from' identities — timer/cron payloads posting to /comment or /action must use from=chaba (or another actor), not a service name; the [verify-bar] text prefix carries provenance instead."
- "verify-add-bar.py's --since filters on journal ENTRY time while watchdog log lines carry minute-granularity PROBE time — boundary probes from the wedge episode can leak into a 'clean window' measurement; 1 extra FAIL at the boundary is conservative, not a regression."
- "Embed queue depth is climbing again (max 76 at 16:55 vs 13 at 14:35, p95=47) — still under the <100 bar but trending; if tomorrow's 24h window FAILs on queue_depth, the embed-burst drain rate is the surface to investigate, not write admission."
