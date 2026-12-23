# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 192444)

## Summary

Seventh re-dispatch of the 2-item spec-gap remainder; this run re-measured
the clean verify window at ~7.2h/24h and closed the last unexplored
in-window risk: tomorrow 02:34 `mddb-backup`'s ~17min native `/v1/backup`
leg against mddb-cms :11027. Confirmed safe by design — the wedge
watchdog's `backup_active()` guard defers restart while the backup unit
is active (restart axis cannot break), the backup writes nothing to cms
(no embed-queue load), and even a worst-case all-probes-fail leg is ~1.3%
of window probes, far under the 5% p95 tolerance.

**Item (3) — done, reconfirmed live** (~19:30 +07): `/v1/health` on
`2.19.14-vectorskip` shows `writeAdmission{inflight:0, limit:16,
refused:0}` + `vectorIndexCheckpoints{fromDisk:19, partial:0,
rebuilt:0}`; watchdog state `consecutive_failures=0, last_status=ok,
last_ok_at=19:25`; the only restart today was the 12:18 wedge restart
(pre-window). Decision+impl+deploy trail:
`docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml`
+ `2026-12-20-writegate-deploy-executed.yml`.

**Verify item — partial, all axes green at ~7.2h/24h.** Window
2026-12-22 12:20→19:30 +07 via `verify-add-bar.py --host idc03 --since
"2026-12-22 12:20"`: 214 canary probes (213 ok / 1 fail — the fail is
the 12:18 wedge-episode boundary probe), all-probe p95=0.0s, ok max=0.2s,
queue depth n=213 p50=2/p95=47/max=76 (0 violations ≥100), 0 watchdog
restarts, 0 cms starts, 0 write-timeout warnings. Queue trend: the
17:29-17:31 burst peaked at 72 and drained to 0 by 17:37 (~4min,
~18 embeds/min); live depth 8/4000. Cannot honestly declare the 24h bar
before ~12:20 2026-12-23. The transient timer
`mddb-embed-verify-24h.timer` remains armed for **2026-12-23 13:00:00
+07**; idc03 uptime 9h45m (no reboot since arming — a reboot would
orphan the transient unit); deployed poster md5
`105ef04e87f402efd25153ff108a66c6` == repo copy in both `~/.local/bin`
and the synced exec checkout.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-22 19:30 +07: /v1/health writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; decision+impl+deploy trail docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "window 2026-12-22 12:20->19:30 +07 measured PASS (214 probes, all-p95=0.0s, queue max=76, 0 watchdog restarts) but only ~7.2h of required 24h elapsed — earliest honest close ~12:20 2026-12-23. Auto-remeasure armed: mddb-embed-verify-24h.timer on idc03 fires 2026-12-23 13:00 +07, posts verdict + re-queues card. Backup-window risk assessed clean. Trail: docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-7.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-window-recheck-7.yml`
  — this dispatch's measurement + backup-window assessment + timer
  re-verify (new)
- `dispatch-outcome-20261222-192444-remainder-of-mddb-embed-throug.md`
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
- "mddb-backup's cms leg is ~17min of native /v1/backup (bbolt read-tx copy + gzip pull) — it writes nothing to cms so embed queue is untouched, and cms-wedge-watchdog's backup_active() guard already defers restart while the unit is active; the only verify exposure is canary probe failures, bounded at ~1.3% of window probes vs the 5% p95 tolerance."
- "A 503 from write-admission counts as a watchdog canary FAIL (ok requires http=200) and as a 10s-floor sample in verify-add-bar — backpressure refusals are safe for the service but still count against the p95 axis if sustained >~72min."
- "Embed queue bursts on cms drain in ~4min at ~18 embeds/min (72->0 observed) — the <100 axis tolerates bursts up to ~5x observed ceiling; job-runs writes don't count (embed-skipped), so bursts come from ada-cms-pages/cms content writes."
- "verify-add-bar.py counts journal ENTRY-time --since boundaries, so the 12:18 wedge-restart probe leaks into any window starting 12:20 — expect exactly 1 boundary FAIL; the auto-remeasure timer's '24 hours ago' window (13:00->13:00) avoids it entirely."
