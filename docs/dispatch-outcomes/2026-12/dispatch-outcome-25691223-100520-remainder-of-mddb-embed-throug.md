# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (re-dispatch 100520)

## Summary

Ninth re-dispatch of the 2-item spec-gap remainder. The overnight
embed-pool outage resolved ~08:27 +07: queue collapsed 279 -> 13 -> 0
in under 4 minutes once the deferred upstream legs (kk-mac, revived
tony-dell tunnel, idc02, con01) carried the pool — tony-omen primary
and nest-bridge remain dead/parked but 4 legs are alive. Queue depth
has stayed <20 since; the post-drain sub-window measures PASS on all
three verify axes.

**Item (3) — done, reconfirmed live** (~10:10 +07): `/v1/health` on
`100.102.134.91:11027` (image `2.19.14-vectorskip`, writegate line)
shows `writeAdmission{inflight:0, limit:16, refused:0}` +
`vectorIndexCheckpoints{fromDisk:19, partial:0, rebuilt:0}`. The 12-22
journal's 78x503 refusals prove the backpressure engages under
saturation; refused=0 now because inflight is low. Decision+deploy
trail: `docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-
decision.yml` + `2026-12-20-writegate-deploy-executed.yml`.

**Verify item — partial, clean window in progress.** Since the 08:29
drain, `verify-add-bar.py --since "2026-12-23 08:30"` shows 48/48
canary probes ok, all-probe p95=0.0s, queue n=48 p50=0/p95=17/
max=18 (0 violations >=100), 0 watchdog restarts, 0 cms starts, 0
write-timeouts. Cannot honestly declare the 24h bar yet.

**Window reset this run.** The armed `mddb-embed-verify-24h.timer`
(fire 13:00 +07) measured "24 hours ago" -> a window containing the 62
banked overnight violations — a foregone FAIL that would only burn
another dispatch. Replaced it: stopped the 13:00 timer and re-armed
`--on-calendar="2026-12-24 09:00:00"` (same unit name, same poster —
md5 `105ef04e87f402efd25153ff108a66c6` == repo). New window
2026-12-23 09:00 -> 2026-12-24 09:00 sits entirely post-drain (30min
margin). Verified armed: NEXT 2026-12-24 09:00 +07. The contaminated
window's FAIL stays on record in trail recheck-8; reversal is one
systemd-run away.

## spec_coverage

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "reconfirmed live 2026-12-23 10:10 +07: writeAdmission{inflight:0,limit:16,refused:0} on 2.19.14-vectorskip; durable-queue alternative assessed+deprioritized in decision doc; trail docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml + 2026-12-20-writegate-deploy-executed.yml"
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: partial
    note: "prior window banked-FAIL (62 queue violations 05:42->08:27 during embed-pool outage; p95+restart axes green throughout). Post-drain sub-window 08:30->10:10 PASS on all axes (48 probes p95=0.0s, queue max=18, 0 restarts). Fresh 24h window armed: mddb-embed-verify-24h.timer fires 2026-12-24 09:00 +07 measuring 09:00->09:00 — verdict + auto-requeue then. Trail: docs/ssot/jobs/mddb/2026-12-23-mddb-embed-verify-window-recheck-9.yml"

## Files changed

- `docs/ssot/jobs/mddb/2026-12-23-mddb-embed-verify-window-recheck-9.yml`
  — drain timeline, clean-window measurement, timer swap record, risks (new)
- `dispatch-outcome-25691223-100520-remainder-of-mddb-embed-throug.md`
  — this doc

## Live actions taken (idc03, reversible)

- `systemctl --user stop mddb-embed-verify-24h.timer` + `systemd-run
  --user --on-calendar="2026-12-24 09:00:00" --unit=mddb-embed-verify-24h
  --collect /usr/bin/python3 ~/.local/bin/mddb-embed-verify-24h-post.py`
  — replaced foregone-FAIL 13:00 remeasure with fresh post-drain window.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-embed-verify-24h.timer'`
  -> NEXT 2026-12-24 09:00:00 +07.
- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "2026-12-23 08:30"`
  -> reproduces the clean sub-window PASS above (grows as window extends).
- After 09:00 +07 tomorrow: card comms carries `[verify-bar]
  auto-remeasure` with the official verdict, then the card auto re-queues.

lessons:
- "A verify-window timer whose --since window already contains banked violations produces a foregone FAIL + a wasted dispatch — check the window's violation coverage BEFORE letting it fire; re-arming from the recovery point is the honest path when the failure is already documented."
- "Embed-pool recovery can be sudden: idc03's queue went 279->13->0 in <4min when deferred legs came alive — don't extrapolate drain rate linearly from the backlog slope."
- "transient systemd-run --user timers: stop the old unit BEFORE re-arming the same --unit name, and re-check `systemctl --user cat` after — OnCalendar/ExecStart are the contract the next dispatch verifies."
- "queue depth counts pending embed CHUNKS (1500-char), not docs — a 279->0 collapse can be a few dozen page updates, not thousands of documents."
