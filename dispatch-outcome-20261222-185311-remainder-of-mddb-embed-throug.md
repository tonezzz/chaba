# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 185311)

## Summary

Sixth re-dispatch of the 2-item spec-gap remainder; this run re-measured
the clean verify window at ~6.6h/24h and cleared the last unexplored
risk: every user timer firing inside the remaining window was checked
and none touch mddb-cms.service. All 3 verify axes remain green; the
armed auto-remeasure timer is confirmed still set for 2026-12-23 13:00
+07 with a byte-identical payload.

**Item (3) — done, reconfirmed live** (~18:56 +07): `/v1/health` on
`2.19.14-vectorskip` shows `writeAdmission{inflight:0, limit:16,
refused:0}` + `vectorIndexCheckpoints{fromDisk:19, partial:0,
rebuilt:0}`; watchdog state `consecutive_failures=0, last_status=ok,
last_ok_at=18:53`; the only restart today was the 12:18 wedge restart
(pre-window). Decision+impl+deploy trail:
`docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml`
+ `2026-12-20-writegate-deploy-executed.yml`.

**Verify item — partial, all axes green at ~6.6h/24h.** Window
2026-12-22 12:20→18:56 +07 via `verify-add-bar.py --host idc03 --since
"2026-12-22 12:20"`: 198 canary probes (197 ok / 1 fail — the fail is
the 12:18 wedge-episode boundary probe), all-probe p95=0.0s, ok max=0.2s,
queue depth n=197 p50=2/p95=47/max=76 (0 violations ≥100), 0 watchdog
restarts, 0 cms starts, 0 write-timeout warnings. Queue trend improved
vs the 17:42 check: no new burst (40 samples since 17:00 max=23, live
depth 0). Cannot honestly declare the 24h bar before ~12:20 2026-12-23.
The transient timer `mddb-embed-verify-24h.timer` remains armed for
**2026-12-23 13:00:00 +07**; deployed poster md5
`105ef04e87f402efd25153ff108a66c6` == repo copy.

**New this run — scheduled-job sweep inside the window.** All user
timers firing between now and window close checked via
`systemctl --user list-timers --all` + ExecStart: memory-standard
(00:38, notify-only script — already ran 18:40 in-window harmlessly),
mddb-backup (02:34, online `/v1/backup` snapshot), mddb-ops-daily-restart
(04:32, restarts mddb-ops:11026 NOT mddb-cms:11027), pre-upgrade-prune
(05:19, backup files only). mddb-restart.timer is Sundays 05:00 —
outside. No scheduled unit can break the window.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-22 18:56 +07: /v1/health writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; decision+impl+deploy trail docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "window 2026-12-22 12:20->18:56 +07 measured PASS (198 probes, all-p95=0.0s, queue max=76, 0 watchdog restarts) but only ~6.6h of required 24h elapsed — earliest honest close ~12:20 2026-12-23. Auto-remeasure armed: mddb-embed-verify-24h.timer on idc03 fires 2026-12-23 13:00 +07, posts verdict + re-queues card. Scheduled-job sweep: nothing inside window touches mddb-cms. Trail: docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-6.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-6.yml`
  — this dispatch's measurement + scheduled-job sweep + timer re-verify
  (new)
- `dispatch-outcome-20261222-185311-remainder-of-mddb-embed-throug.md`
  — this doc

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  → NEXT 2026-12-23 13:00:00 +07.
- `ssh idc03 'md5sum ~/.local/bin/mddb-embed-verify-24h-post.py'` →
  `105ef04e87f402efd25153ff108a66c6` == repo
  `scripts/mddb/verify-add-bar-post.py`.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-22 12:20"`
  → reprints the partial-window PASS above.
- After the timer fires: card comms carries `[verify-bar]
  auto-remeasure` with VERDICT=PASS|FAIL, then the card is auto re-queued
  for the declare-done dispatch.

lessons:
- "verify-add-bar.py's watchdog_state came back null on one run — the per-command ssh in run() returns '' on any transient failure and json.loads('') -> {}; re-check state.json directly before treating null as signal."
- "Before declaring a time-gated verify window safe, sweep `systemctl --user list-timers --all` on the target for EVERY unit firing inside the remaining window and read each ExecStart — tonight's mddb-ops-daily-restart/memory-standard/backup/prune all land inside the window but only ops-daily-restart restarts anything, and it's mddb-ops:11026 not the cms canary."
- "mddb-embed-throughput-idc03-spec-gap has now burned 6 dispatches today re-measuring the same partial window — the auto-remeasure timer design is working; each re-dispatch's marginal value is the trend check (queue max held 76, no new burst since 17:42) plus catching a reboot that would orphan the transient timer."
