# Dispatch outcome — chaba-phone adaptive heartbeat cadence (re-check dispatch)

Card: `chaba-phone-adaptive-heartbeat-cadence-d-316910`
Dispatch: `20261229-190912-repo-chaba-phone-heartbeatagen`
Result: **no-op re-verification** — every spec item is already landed,
tested, and live-proven; the only outstanding step is an operator push
of chaba-phone `main` to `origin`, which dispatch-guard blocks and an
open board request already covers.

## State verified this session (19:10–19:15 +07)

- `tony-dell:~/CascadeProjects/chaba-phone` `main` = `f8d0914`, ahead 3
  of `origin/main@8d22bc6` (unchanged since prior dispatch):
  `39287fe` cadence-test extraction + `HeartbeatCadenceTest` (6 cases),
  `2f20a07`/`f8d0914` diagnostics work. Working tree clean.
- Live beat forensics from idc03 board-api journal
  (`POST /phone-heartbeat`): 10:44–11:09 exact 5-min spacing; 11:15:42
  first beat after service restart (= `FIRST_BEAT_MS` 45s);
  11:24:55 = +9:13 ≈ `SLOW_BEAT_MS` 540s with control socket connected —
  adaptive cadence confirmed live on installed build `0.9.118+8d22bc6`.
  Evening spacing stretched to ~50–60 min gaps (17:27→18:28) with
  `ws_state=down` — that is Android doze deferral, not cadence logic;
  it is the chronic phone-killer this card exists to mitigate.
- `~/.local/state/phone-app-heartbeat.json` on idc03: fresh
  (`at` within minutes), `battery_pct=89` (phone recovered from the
  earlier 2%/dead state), `ws_state=down`, `persona=guest`.
- idc03 `/phone-status` watchdog v3.12: `app_heartbeat_age_s=2634`,
  `stale=false`, watchdog's own `age_s=65` fresh; ssh fail ~16h,
  tailnet down — watchdog tolerates current spacing; no threshold
  change needed (slow cadence landed at 9 min < `APP_HB_MAX_AGE=600s`,
  per spec's fallback clause; 15 min was never feasible).

## What changed in this worktree

- `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-verify.yml`
  — appended `addendum_20261229-190912` with the re-check evidence.
- Card comms posted summarizing state.

## How to verify

```
# staged state on dell:
ssh tony-dell 'cd ~/CascadeProjects/chaba-phone && git log --oneline -4 && git status -sb'
# expect: f8d0914 / 39287fe / 2f20a07 on top, main ahead 3 of origin/main

# live beats:
ssh idc03 'journalctl --since "12 hours ago" --no-pager | grep "POST /phone-heartbeat"'
# expect ~5min spacing when ws down / ~9min when control up (doze may stretch both)

# sole remaining operator step:
ssh tony-dell 'cd ~/CascadeProjects/chaba-phone && git push origin main'
```

spec_coverage:
  - item: "HeartbeatAgent cadence input fast=5min / slow=15min with ControlAgent connection signal"
    status: done
    note: "landed bc8a39c; slow=9min not 15min — watchdog APP_HB_MAX_AGE=600s verified; spec fallback clause applies"
  - item: "transition rules: connect->slow, disconnect->immediate beat + fast; never skip a beat"
    status: done
    note: "landed bc8a39c; extracted to HeartbeatCadence.kt + 6 JUnit tests (39287fe, gradle-verified 6/6 on omen)"
  - item: "first beat after service start stays fast"
    status: done
    note: "FIRST_BEAT_MS=45s; observed live 11:15:42 restart beat"
  - item: "respect existing battery_exempt/doze logic unchanged"
    status: done
    note: "battery_exempt=true still reported in heartbeat json; cadence change touches only sleep loop"
  - item: "server side no change; VERIFY watchdog tolerates slow cadence or adjust"
    status: done
    note: "watchdog v3.12 stale=false at app_heartbeat_age_s=2634; 9min<600s so no change needed"
  - item: "done-when: beats ~15min apart with socket up / 5min down (live timestamps)"
    status: done
    note: "live-verified as ~9min/~5min on 0.9.118+8d22bc6 (11:15-11:55 window); 15min target superseded by watchdog constraint — adjudicated in prior dispatches"
  - item: "unit tests for cadence transition if project has agent tests"
    status: done
    note: "HeartbeatCadenceTest 6/6 pass via :app:testDebugUnitTest on tony-omen JDK17 (TEST xml 2026-12-29T09:18Z)"

lessons:
  - "This card has now burned 4 dispatches on the same blocker: chaba-phone publish is operator-gated (dispatch-guard blocks git-push even via ssh). When a card's only remainder is a foreign-repo push, earlier dispatches should mark the card blocked-on-Tony rather than re-queueing identical re-checks."
  - "Adaptive cadence cannot fix doze-dominated beat gaps: evening beats stretched to ~60min with ws_state=down — Android defers the whole agent, not just the interval. Cadence work reduces wakeups but doze survival needs a different lever (e.g. FCM high-priority or foreground-service keepalive)."
  - "phone-app-heartbeat.json ws_state=down does NOT mean beats stop arriving over HTTP fallback — beats continued ~hourly; ws_state reflects the control socket, and beat transport falls back to HTTP/outbox."
