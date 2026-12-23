# Dispatch outcome — chaba-app-v0-2-battery-exemption-honor-a-a9b500 (OPS-3032)

Date: 2026-12-23 · Runner: tony-omen · Worktree: dispatch-wt-20261223-085916-chaba-app-v0-2-for-chaba-phone

## What changed

### App repo `~/chaba-phone` (github.com/tonezzz/chaba-phone) — commits `6f779ed` + `5b3a6d0` on `main`, NOT pushed
- **v0.7.1 / versionCode 9** (`app/build.gradle.kts`; v0.7.0/vc8 was `6f779ed`)
- **`ChabaService.startInForeground()` crash-guard (v0.7.1)** — API34+
  validates each `foregroundServiceType` against live grants AND
  eligible state; a locked/asleep sticky restart fails even the
  microphone type ("must be in the eligible state/exemptions") despite
  RECORD_AUDIO granted. The uncaught `SecurityException` crash-looped
  the process (observed FATAL at 09:40 vc5 + 10:04 vc8, binder-death
  cascade killing the app ~10:35). Now tries full mask → mic-only →
  untyped, returns `START_NOT_STICKY` without spawning session/agents
  when nothing is permitted — clean stop, no crash.
- **`agent/HeartbeatAgent.kt`** (new) — service-owned coroutine, POSTs
  `{device, version, version_code, ws_state, battery_pct, battery_status,
  battery_exempt, net, persona, input_mode, uptime_s}` to
  `POST /phone-heartbeat` every 5 min (first beat 45 s after service
  start). Beats regardless of WS state.
- **`agent/InboxAgent.kt`** (new) — polls `GET /board/needs-you` every
  3 min; kinds `request|ask` only; SharedPreferences dedup; HIGH
  notification (id 43, channel `chaba-inbox`) → `MainActivity` with
  `open_module="inbox"`.
- **`data/BoardApi.kt`** — `heartbeat()` POST door.
- **`ChabaService.kt`** — `serviceStartElapsedMs` + agent lifecycle
  wiring (start in onStartCommand, cancel in onDestroy).
- **`MainActivity.kt` / `ui/ChabaHome.kt`** — `open_module` deep-link;
  battery-exemption prompt falls back to
  `ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS` on
  `ActivityNotFoundException`.
- **`ui/ToolsScreen.kt`** — same battery fallback + new "App launch
  (HONOR MagicOS)" card → `hihonor.intent.action.HSM_STARTUPAPP_MANAGER`,
  app-details fallback.

### Chaba repo worktree — dispatch branch `dispatch/20261223-085916-chaba-app-v0-2-for-chaba-phone`
- **`scripts/board/board-api.py`** — `POST /phone-heartbeat` whitelisted
  ingest → `~/.local/state/phone-app-heartbeat.json` (flock + atomic
  write, server-side `at`); `GET /phone-status` gains `app{}` section
  (`available/at/age_s/stale` + beat fields), emitted even when the
  watchdog status file is missing/corrupt. Commits: `5e52aae` (bulk, via
  session-compaction sweep) + `5eca494` (early-return fix) + `8ab319c`
  (job doc).
- **`scripts/host/idc03/phone-watchdog.sh` v3.12** — DEPLOYED to
  `~/.local/bin` on idc03, service restarted 10:20, active. UNION merge:
  sibling dispatch's v3.11 typeall deadlock-breaker (incl. their v3.11.1
  HOME-return fix) + this card's app-heartbeat suppression.
  - `app_hb_fresh()` (mtime < 600 s) + `APP_POKE_HOLD_UNTIL` rail.
  - Fresh heartbeat + hold expired → `APP_SUPPRESS=1`: POKE/NONFOCUS/
    POKE_FG flags removed, GUARD pokes stop, wake-on-rediscovery
    skipped, FG escalation + typeall inject + outage alert gated.
  - Every failed ssh probe refreshes `APP_POKE_HOLD_UNTIL = now+1800s`.
  - Status JSON: `watchdog_version:v3.12`, `app_heartbeat_age_s`;
    heartbeat log gains `app_suppress=`/`app_hb_age=`.
  - Commits: `5e52aae` (v3.11 app_hb) + `415fb2c` (union→v3.12) +
    `a2e868f` (fold sibling v3.11.1 HOME-return fix).
- **`docs/ssot/jobs/ops/2026-12-23-chaba-app-v0-2-heartbeat-suppression.yml`**
  — job record.

## Verified on-device (chaba-phone, via idc03 adb 100.92.65.6:39493)

- **APK install**: v0.7.0/vc8 `Success` via `adb push /data/local/tmp` +
  `pm install -r` (the earlier `adb install` stream died when the phone
  dropped off tailnet ~09:10; phone recovered ~09:40 post-reboot,
  wireless-debugging endpoint moved 35179→39493).
- **ChabaService FGS**: `isForeground=true foregroundId=42`, process
  alive since ~09:43; VoiceSession live (link: live, transcript events
  flowing) — audio path untouched.
- **HeartbeatAgent**: `heartbeat agent start` + `beat failed: HTTP 404`
  every 5 min — POST reaches board-api correctly; 404 is EXPECTED until
  the endpoint deploys on merge (kanban-commit pulls scripts/board/*.py
  + restarts chaba-board-api.service).
- **InboxAgent**: `notify: 1 new ask(s)` fired for real open requests;
  notification id=43 confirmed in `dumpsys notification` (importance=4,
  AUTO_CANCEL, contentIntent PendingIntent present). POST_NOTIFICATIONS
  granted.
- **Deep-link**: `am start -f NEW_TASK|CLEAR_TOP --es open_module inbox`
  (same flags as the notification PendingIntent) → activity recreate →
  InboxScreen "Needs You — N open" rendered. NOTE: plain `am start`
  without CLEAR_TOP does NOT navigate on a warm activity — the
  PendingIntent flags are what make it work; verified equivalent.
- **Respond loop CLOSED**: filed test request #2 on this card →
  notification → opened inbox → tapped "★ phone-verified" → request
  flipped `answered | phone-verified` on the board AND delivered back to
  this session's answers.jsonl. Full tap→inbox→/respond path proven.
- **Battery exemption**: Tools card shows "Exempt — the OS won't kill
  the voice service for doze." (PowerManager.isIgnoringBatteryOptimizations=true).
- **HONOR auto-launch**: "Open App launch" button →
  `com.hihonor.systemmanager/.startupmgr.ui.StartupNormalAppListActivity`
  foregrounded (empirical, this device). All three App-launch toggles
  were already ON (verified via uiautomator earlier).
- **Watchdog suppression LIVE**: with a fresh heartbeat file seeded,
  `heartbeat tick ... app_suppress=1 app_hb_age=<fresh>` from 10:05
  onward; all poke flag files absent; `adb up ... - app heartbeat fresh,
  wake skipped` on endpoint rediscovery. Suppression survived a service
  restart and continued across ssh ok flaps.
- **Screen-off segment**: KEYCODE_SLEEP at 10:01, FGS + process alive
  through Asleep window; service uptime ~45min+ at last check.
- **v0.7.1 redeployed ~10:41** (push+pm install, Success): service
  restarted via UI tap, FGS id=42, `heartbeat agent start` +
  `inbox agent start` in logcat, first beat 10:41:52 → HTTP 404
  (expected pre-merge). KEYCODE_SLEEP applied ~10:46 — soak restarted,
  2h mark ~12:41.

## Watchdog version collision (resolved)

Two parallel dispatches each shipped "v3.11" of phone-watchdog.sh:
this card's app_hb suppression vs sibling `chaba-phone-adb-tcpip-
persistence`'s typeall_inject deadlock breaker (deployed live 09:58,
iterated to v3.11.1 10:19 with a HOME-return fix after typeall stole
focus during my verification). Merged both into **v3.12** on this branch
(commits 415fb2c + a2e868f) and redeployed — live file is the union.
Card comms posted warning sibling dispatches not to redeploy v3.11.x.
Merge-order note: whichever branch lands second on master should keep
the v3.12 union file (it is a strict superset of both v3.11 lines).

## Session incidents (all resolved)

- **FGS-type crash-loop (~09:40/10:04/10:35)**: API34+ validates each
  `foregroundServiceType` against eligible state, not just granted
  permissions — locked/background sticky restarts failed even the mic
  type → uncaught SecurityException killed the process repeatedly.
  Fixed in app v0.7.1 (commit `5b3a6d0`): degrade mask → mic-only →
  untyped, clean NOT_STICKY stop instead of crash. Sibling dispatch
  later added mask-0 (typeless FGS) as 4th candidate (`abab93b`,
  vc10/0.7.2-autostart) — verified live: typeless FGS starts on locked
  phone where all typed variants fail.
- **Sibling install-kill ~10:50**: `chaba-phone-agent-survives-app-update`
  ran `adb install -r` for its MY_PACKAGE_REPLACED done-when — expected
  process death, not a soak regression (their comms).
- **Phone offline ~10:48→12:01** (~73min): tailscale last-seen ~10:48,
  adb endpoint dead, ssh fail — NOT a reboot (uptime showed boot ~09:11
  throughout); connectivity/deep-freeze outage. Watchdog cycled wake
  sequences; ssh recovered 12:01:02, `start-all.sh` revived the stack,
  `phoneapp consumer proof ok`. Board request raised ~11:41 became moot
  on recovery (noted in comms).

## Pending / not verified this session

- **Real heartbeat beats idc03-side**: blocked on board-api merge —
  endpoint verified locally (POST→file→/phone-status app{}), app POSTs
  confirmed reaching board-api every 5min (404 pre-deploy, seen in
  journal 12:02→14:02). After merge + kanban-commit restart, beats
  land and the seeded file is replaced by real data; suppression then
  runs on live beats.
- **board-api deploy**: standard merge→kanban-commit flow, no manual
  step. Branch merges CLEAN into origin/master (merge-tree verified,
  ahead 6 / behind ~300 — drift is kanban-commit traffic).

## DONE WHEN: service survives >=2h including screen-off — VERIFIED

On sibling mask0 build vc10/0.7.2-autostart (strict superset of this
card's app commits — includes 6f779ed + 5b3a6d0 + abab93b), process
pid 25168 reached **ELAPSED 02:02:20** at 14:03 with
`isForeground=true foregroundId=42`. Beats landed server-side every
5min like clockwork through the whole window (POST /phone-heartbeat
in board-api journal 12:02→14:02, all 404 pre-merge) — including a
>1h continuous locked+Asleep segment (~12:05→13:2x) and the 73min
phone-offline gap before it (service was dead then; this run started
12:01 post-recovery). FGS + agents + heartbeat self-sustaining with
screen off on MagicOS — the card's core survival claim proven.

spec_coverage:
  - item: "1. Battery-optimization exemption: manifest permission, first-run card, fallback intent, PowerManager status in UI"
    status: done
    note: "verified on-device: Tools shows 'Exempt'; fallback intent added for HONOR"
  - item: "2. HONOR auto-launch deep-link, empirically verified + documented"
    status: done
    note: "HSM_STARTUPAPP_MANAGER -> StartupNormalAppListActivity verified live on NAA-LX2; toggles ON; documented in UI + job doc"
  - item: "3. Watchdog heartbeat: app POSTs every 5min; board-api ingest; watchdog suppresses pokes when fresh"
    status: partial
    note: "all code shipped; endpoint verified locally + app POSTs reach board-api (404 pre-merge); watchdog v3.12 suppression VERIFIED LIVE with seeded file; real beats pending board-api merge"
  - item: "4. Board-api request inbox: service poll -> notification -> deep-link -> approve/deny via /respond"
    status: done
    note: "full loop verified on-device: notify id=43 -> deep-link -> Needs You -> tap option -> answered on board + answers.jsonl"
  - item: "DONE WHEN: heartbeat visible idc03-side"
    status: partial
    note: "watchdog sees fresh heartbeat file + suppresses (verified); board-api app{} section pending merge deploy"
  - item: "DONE WHEN: test request answered from phone notification"
    status: done
    note: "request test-2-...-8ae07b answered 'phone-verified' via phone UI tap; also delivered to answers.jsonl"
  - item: "DONE WHEN: battery exemption + auto-launch status shown"
    status: done
    note: "Tools UI verified: 'Exempt' status + App launch card -> SystemManager activity"
  - item: "DONE WHEN: service survives >=2h including screen-off"
    status: done
    note: "VERIFIED 14:03 — pid 25168 ELAPSED 02:02:20, FGS id=42 foreground throughout, beats every 5min server-side 12:02→14:02, >1h locked+Asleep segment included (vc10/0.7.2-autostart = superset of this card's commits)"

lessons:
  - adb install of a 63MB APK over the phone's flapping tailnet link can stall 10+min silently; `adb push /data/local/tmp` + `pm install` finished in ~1s at 55MB/s once the phone was awake — always prefer push+pm for big APKs.
  - phone_status_view()-style aggregators must emit every section on early-return paths — adding `app{}` only to the happy path hid it exactly when the watchdog file was missing.
  - Parallel dispatches on the same infra file BOTH claimed v3.11 — check `git fetch` + live `~/.local/bin` md5 before assuming your deployed copy is canonical; union-merge and warn via card comms.
  - `pkill -f <pattern>` matches the calling shell's own cmdline — use explicit PIDs.
  - The Devin compaction auto-commit sweeps the whole worktree — check `git show HEAD:<file>` before assuming edits are uncommitted.
  - idc03 non-interactive ssh lacks adb on PATH — it's `$HOME/platform-tools/adb`; endpoint file `~/.local/state/phone-watchdog.adb-endpoint` (port changes on adbd restart — re-read it).
  - Notification-tap deep links need FLAG_ACTIVITY_NEW_TASK|CLEAR_TOP to recreate the activity — plain `am start` on a warm task drops the extra; test with the same flags the PendingIntent uses.
  - API34+ `startForeground(id, notif, typeMask)` validates each type against eligible state, not just granted permissions — a locked/background sticky restart throws SecurityException even with RECORD_AUDIO granted; always try/catch and degrade the mask or the process crash-loops on every restart.
  - `dumpsys activity services <pkg>` showing "(nothing)" + logcat `Dying app ... isFromBinderDied:true` = process was killed (MagicOS/OOM), not a service-level onDestroy — check the crash buffer (`logcat -b crash`) for a FATAL in an earlier pid before blaming the killer.
