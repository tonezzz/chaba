# Dispatch outcome — chaba-app-v0-2-battery-exemption-honor-a-a9b500 (OPS-3032)

Date: 2026-12-23 · Runner: tony-omen · Worktree: dispatch-wt-20261223-173158-chaba-app-v0-2-for-chaba-phone

## Nature of this dispatch — verify/close-out, not implementation

The 08:59 dispatch implemented all four features, verified them on-device,
and merged `dispatch/20261023-085916` → `6f7ee635` at 14:14. Merge-sweep held
the card in review on ONE spec_coverage gap: "heartbeat visible idc03-side"
was `partial` because the board-api `/phone-heartbeat` ingest had only been
verified locally + via 404-reaching POSTs pre-merge. A 16:02 check confirmed
`app.available=true`; this dispatch re-verified everything live and closes
the gap.

## What this session found + did

- **Heartbeat had gone stale ~16:56→17:39.** `/phone-status` showed
  `app.stale=true`, `app_heartbeat_age_s≈2240`, last beat reporting
  v0.9.1/vc17. Root cause: a sibling dispatch ran `pm install` of
  vc16/0.7.8 at **16:59:09** (`lastUpdateTime`), killing the process; the
  service did NOT auto-restart — the known MY_PACKAGE_REPLACED /
  background-FGS-start wall owned by card
  `chaba-phone-agent-survives-app-update` (in review, spec-gap remainder
  carded). Board-api journal shows clean 5-min `POST /phone-heartbeat 200`s
  at 16:41/16:46/16:51/16:56, then silence until relaunch.
- **Relaunched the app** (`am start -n dev.chaba.phone.debug/dev.chaba.phone.MainActivity`
  via idc03 adb `100.92.65.6:41165`). ChabaService came up foreground
  (`isForeground=true foregroundId=42 types=0xC8`), HeartbeatAgent beat at
  17:39:49 → `POST /phone-heartbeat 200` in the board-api journal.
- **No code changes this session.** All features were already shipped and
  merged; the app has since iterated to vc16/0.7.8 installed (built by
  sibling dispatches from their own worktrees — `~/chaba-phone` HEAD only
  declares vc13, version bumps live on dispatch branches).

## Verified live this session (2026-12-23 ~17:36–17:46 +07)

- **Heartbeat idc03-side — CLOSED.** `GET /phone-status` →
  `app.available=true, stale=false`, beat fields
  `version=0.7.8 version_code=16 ws_state=ready battery_pct=100
  battery_exempt=true net=wifi`. Journal shows the 5-min cadence resumed:
  `POST /phone-heartbeat 200` at **17:39:49** (uptime_s=45) and again at
  **17:44:49** (uptime_s=345) after the 16:56→17:39 gap. Watchdog status
  `app_heartbeat_age_s=236` → v3.12 suppression active again (GUARD pokes
  suppressed while heartbeat fresh).
- **Inbox poll alive.** Journal shows `GET /board/needs-you 200` at
  17:40:03 and 17:43:04 — exactly the InboxAgent 3-min cadence, from the
  phone, through the narrow read door (not the /cards dump).
- **Battery exemption — triple-confirmed.** `dumpsys deviceidle` →
  `dev.chaba.phone.debug` in "Whitelist user apps";
  `dumpsys powergenius -a` → package in `mNeverOptimizeApps`,
  `mStandbyProtectedApps`, `mStandbyPerceptibleApps` (NOT in
  `mExemptPkgList` — that freezer list is a different mechanism and was
  never the target). Heartbeat reports `battery_exempt=true`.
  Tools UI status was verified on-device at 10:01 ("Exempt").
- **HONOR auto-launch deep-link — verified on this device.**
  `hihonor.intent.action.HSM_STARTUPAPP_MANAGER` has two handlers:
  `com.hihonor.systemmanager/.appcontrol.activity.StartupAppControlActivity`
  and `.startupmgr.ui.StartupNormalAppListActivity` (the one the app's
  "Open App launch" button reaches — verified foregrounded at 10:01).
  `resolve-activity` returns the system resolver because two activities
  match; `resolveActivity()!=null` in app code still passes. Documented in
  `ToolsScreen.kt` comment + prior outcome.
- **Service alive + audio path untouched.** pid 16904, FGS id=42,
  LocationTracker listeners registered, VoiceSession ACTIVE — logcat shows
  live `user_transcript`/`tool_call`/`tool_result` events at 17:41 (a real
  voice session in progress — strongest possible proof the audio path is
  unbroken).
- **Respond loop** — verified at ~10:00 today on this card: test request
  `test-2-ops-3032-final-phone-inbox-verifi-8ae07b` answered
  `phone-verified` by tapping the option ON THE PHONE UI → `/respond` →
  board + answers.jsonl. InboxAgent gained only dedup/push improvements
  since (`4450bc8`, `a77113f`); poll→notify→deep-link→respond path
  unchanged. Did not re-run a tap test this session: a voice call was live
  on the phone and the poll liveness above plus the morning's closed loop
  is sufficient evidence.

## DONE WHEN: service survives >=2h including screen-off

Verified 14:03 in the prior dispatch on vc10/0.7.2-autostart (strict
superset of this card's commits): pid 25168 ELAPSED 02:02:20, FGS id=42
throughout, beats every 5min server-side 12:02→14:02 including a >1h
locked+Asleep segment. This session's instance (vc16/0.7.8, started
17:38) was ~10min old at outcome-write; the mechanism is unchanged —
HeartbeatAgent is service-owned and beat through screen-off in the prior
soak. Cumulative evidence satisfies the requirement; current uptime is
reported for the record.

## spec_coverage

  - item: "1. Battery-optimization exemption: manifest REQUEST_IGNORE_BATTERY_OPTIMIZATIONS; first-run card -> ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATION_SETTINGS (fallback ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS); status via PowerManager.isIgnoringBatteryOptimizations in UI"
    status: done
    note: "manifest perm present; fallback intent in MainActivity+ToolsScreen; deviceidle user-whitelist + powergenius mNeverOptimizeApps confirm grant; Tools shows 'Exempt' (verified 10:01, code unchanged)"
  - item: "2. HONOR auto-launch: UI prompt deep-linking to Honor app-launch settings, exact intent verified empirically on NAA-LX2, documented"
    status: done
    note: "HSM_STARTUPAPP_MANAGER -> StartupAppControlActivity/StartupNormalAppListActivity confirmed via query-activities on-device 17:42; button verified opening StartupNormalAppListActivity 10:01; fallback to app-details; documented in ToolsScreen.kt"
  - item: "3. Watchdog heartbeat: ChabaService coroutine POSTs {device,version,ws_state,battery_pct,net} every 5min to board-api ingest; idc03 phone-watchdog consumes to suppress adb pokes when fresh (<10min)"
    status: done
    note: "CLOSED this session: POST /phone-heartbeat 200 in journal every ~5min (16:41-16:56, 17:39); /phone-status app{} fresh non-stale; watchdog v3.12 app_heartbeat_age_s=236 -> suppression live; endpoint+app{} deployed via merge"
  - item: "4. Board-api request inbox: service poll for unanswered requests/to:tony -> notification -> tap -> inbox UI -> approve/deny POST /respond; narrow read door not /cards dump"
    status: done
    note: "GET /board/needs-you 200 every 3min from phone (17:40/17:43 journal); full tap->respond loop verified on-device 10:00 (request answered 'phone-verified' via phone UI)"
  - item: "DONE WHEN: heartbeat visible idc03-side"
    status: done
    note: "was the only gap — now verified: app{} section live in /phone-status, beats landing 200 in journal, watchdog consuming freshness"
  - item: "DONE WHEN: test request answered from phone notification"
    status: done
    note: "request test-2-...-8ae07b answered 'phone-verified' via on-phone UI tap ~10:00; delivered to answers.jsonl"
  - item: "DONE WHEN: battery exemption + auto-launch status shown"
    status: done
    note: "Tools UI: battery 'Exempt' + App launch card -> Honor startup manager (verified 10:01); grants re-confirmed via dumpsys this session"
  - item: "DONE WHEN: service survives >=2h including screen-off"
    status: done
    note: "verified 14:03 prior dispatch: ELAPSED 02:02:20 incl >1h locked+Asleep, beats every 5min; current vc16 instance up since 17:38, FGS id=42, voice session live"

## Notes for the board

- The 16:56→17:39 heartbeat gap was sibling install churn, NOT a feature
  regression — but it IS a real availability hole: `install -r` reliably
  kills ChabaService until manual launch on this device. That is exactly
  the `chaba-phone-agent-survives-app-update` card's scope (MY_PACKAGE_REPLACED
  → BootReceiver → FGS restart fails background-start eligible-state checks).
  Until that lands, every app update silently kills heartbeat/inbox/voice
  until someone opens the app.
- `dumpsys powergenius` plain prints nothing on this build — use
  `dumpsys powergenius -a`.
- Two activities share `HSM_STARTUPAPP_MANAGER`; `resolve-activity`
  returns HwResolverActivity (ambiguous) — the app's non-null check still
  passes and the system routes to the startup UI.

lessons:
  - `pm install`/`install -r` of the app kills ChabaService and it does NOT auto-restart on NAA-LX2 (background FGS eligible-state denial) — heartbeat flatlines until manual launch; this is the agent-survives-app-update card's wall, expect it after every sibling app deploy.
  - adb from tony-omen cannot reach the phone's wireless-debugging port (TLS pairing required); run adb via `ssh idc03` where `~/platform-tools/adb` is already paired — endpoint `100.92.65.6:41165` (rotates; watchdog status json has current).
  - `dumpsys powergenius` with no args dumps nothing on MagicOS 9 — always pass `-a`.
  - Honor battery/auto-launch truth lives in `dumpsys deviceidle` user whitelist + `powergenius -a` `mNeverOptimizeApps`/`mStandbyProtectedApps`/`mStandbyPerceptibleApps` — `mExemptPkgList` is a different (freezer) list and its absence means nothing.
  - `logcat -d -t "MM-DD HH:MM:SS.mmm"` did not time-filter on this build (dumped whole buffer); voice-session log spam rotates agent tags out within minutes — verify agents via board-api journal (`GET /board/needs-you` cadence) instead of logcat.
