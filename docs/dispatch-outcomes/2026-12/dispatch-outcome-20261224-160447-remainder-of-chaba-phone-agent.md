# Dispatch outcome — chaba-phone-agent-survives-app-update-spec-gap (OPS-3125 remainder)

## Result: DONE-WHEN VERIFIED LIVE, twice — plus WorkManager keepalive shipped and observed firing

Both uncovered spec items are now delivered. The prior dispatch's open
hypothesis (typeless FGS mask=0) was tested on-device and **disproven** —
API34+ prohibits type-none outright — and replaced by a working
`specialUse` FGS fallback. The phone now runs the verified build
(vc70 / 0.9.70+77bd33f) with the service foreground across app updates
on a locked, secure-keyguard device.

### What changed (chaba-phone repo, tony-omen worktree `~/chaba-phone-updfix`, branch `fix/app-update-survival`, unpushed/unmerged)

Based on `dispatch/20261223-persona-icon-menu-v2` tip (contains main@4af65f9):

- `7e8609d` — cherry-pick of prior `abab93b` mask=0 experiment
  (**superseded** by 77bd33f; kept in history only).
- `0aec802` **feat(service): WorkManager keepalive** — new
  `agent/KeepAliveWorker.kt`: `KeepAliveWorker` (CoroutineWorker,
  restarts `ChabaService` via `startForegroundService` when
  `ChabaService.running == false`), `KeepAliveScheduler`
  (PeriodicWorkRequest 15min, `ExistingPeriodicWorkPolicy.KEEP`, no
  constraints), `KeepAliveInitializer` (androidx.startup, registered in
  the existing `InitializationProvider` meta-data — same pattern as
  `DcimSyncWorker`). Covers the spec's "JobScheduler periodic keepalive
  or WorkManager" item via WorkManager (already a project dep, persists
  across reboot, resurrects the process even after full LMK kill).
- `77bd33f` **fix(service): specialUse FGS fallback** —
  `ChabaService.startInForeground()` candidates now
  `[fgTypeMask(), MICROPHONE, FOREGROUND_SERVICE_TYPE_SPECIAL_USE]`;
  manifest gains `FOREGROUND_SERVICE_SPECIAL_USE` permission,
  `foregroundServiceType="...|specialUse"`, and
  `PROPERTY_SPECIAL_USE_FGS_SUBTYPE`. AOSP
  `ForegroundServiceTypePolicy` marks specialUse
  `foregroundOnlyPermission=false` — no while-in-use eligible state
  needed, unlike every mic/camera/location variant.

### Verified live on the Honor NAA-LX2 (adb via idc03, phone Asleep + mDreamingLockscreen=true, secure keyguard)

1. **DONE-WHEN pass A (16:37 +07)** — `adb install -r` vc69→vc70 over a
   cached process: `Start proc … for broadcast {BootReceiver}` +0.2s →
   `Background started FGS: Allowed … SYSTEM_ALERT_WINDOW_PERMISSION …
   PACKAGE_REPLACED` → typed masks 0xc8/0x80 fail → **specialUse
   succeeds: `isForeground=true types=0x40000000`** → `agent loop
   start`. Termux force-stopped (watchdog stopped for isolation) →
   `phone-cmd: status` posted → **`[chaba-phone] phone-cmd (pushed)
   status` reply <60s** with device JSON.
2. **DONE-WHEN pass B (16:41 +07, the literal spec)** — same APK
   `install -r` over the **running** FGS (types=0x40000000): broadcast →
   proc start +1.4s → FGS allowed → `PhoneCmdAgent: agent loop start`
   +1.2s → `isForeground types=0x40000000`. Second `phone-cmd: status`
   → pushed reply <60s. Both answers via `/ws-control` push; the 120s
   poll path remains as fallback — ~2min budget satisfied.
3. **KeepAliveWorker observed**: fired ~1s after first install's process
   start ("ChabaService down — restart requested" → `onStartCommand`),
   and logged "periodic keepalive scheduled (every 15min)" on the second
   install's process start.
4. **mask=0 disproven on-device**: `startForeground mask=0x0 failed:
   Starting FGS with type none … has been prohibited`.
5. **Restore**: `phone-watchdog.service`+`.timer` restarted; its
   escalation injected `bash ~/start-all.sh` ~2min after the Termux
   force-stop → `:8000`/`:8022` LISTEN again — production recovery path,
   no manual step. Phone left running vc70 with FGS up.

### Caveats / follow-ups

- Secure keyguard (`locksettings get-disabled=false`) makes remote
  unlock impossible — the "running service while locked" precondition
  was only reachable after the specialUse build itself was installed;
  pass A additionally covered the harder cold-start (cached/dead
  service) case. Both passed.
- specialUse FGS carries no mic/camera/location types: after a
  locked-update restart the service is foreground but while-in-use
  types are absent until the next eligible-state start (app open).
  phone-cmd/heartbeat/inbox/control agents are unaffected; voice mic
  capture may be limited in that window — acceptable degradation vs.
  the previous total agent loss.
- **`fix/app-update-survival` is unmerged** — next build from
  chaba-phone canonical main regresses without it. Follow-up card
  filed for the merge.
- Prior `fix/fgs-typeless-mask0` branch/worktree superseded.

### How to verify

- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-app-update-survival-verify.yml`
- On-device: `adb shell dumpsys activity services dev.chaba.phone.debug`
  → `isForeground=true types=0x40000000`; logcat shows
  `Start proc … for broadcast {BootReceiver}` within ~2s of
  `adb install -r`; card `honor-phone-devnest-edge-eval` comms carry
  the two `[chaba-phone] phone-cmd (pushed) status` replies (16:39, 16:42 +07).
- Re-run: `adb install -r <new debug apk>` on the locked phone → same
  chain; `phone-cmd: status` on the eval card answers <60s.

spec_coverage:
  - item: "DONE-WHEN: install -r a new debug APK over a running service on the locked phone and confirm PhoneCmdAgent answers phone-cmd: status within ~2min without touching the phone"
    status: done
    note: "verified twice live 2026-12-24 16:37/16:41 +07 — pass B is the literal spec (running FGS types=0x40000000, locked phone); PhoneCmdAgent answered via ws-control push <60s both times; trail doc has logcat evidence"
  - item: "Alternative/complement: JobScheduler periodic keepalive or WorkManager"
    status: done
    note: "KeepAliveWorker (WorkManager periodic 15min, androidx.startup-armed) shipped in 0aec802 on fix/app-update-survival and observed scheduling+firing live on-device"
  - item: "add a BroadcastReceiver for android.intent.action.MY_PACKAGE_REPLACED that startForegroundService()s ChabaService (parent spec, previously done)"
    status: done
    note: "0df240e on main + re-verified live: broadcast delivered +0.2-1.4s on every install -r this session"

lessons:
  - "typeless FGS (startForeground mask 0) is PROHIBITED on API34+/targetSdk34 — 'Starting FGS with type none has been prohibited'; the escape hatch is FOREGROUND_SERVICE_TYPE_SPECIAL_USE (0x40000000), which AOSP marks foregroundOnlyPermission=false so it needs no while-in-use eligible state"
  - "specialUse FGS needs FOREGROUND_SERVICE_SPECIAL_USE (install-time) + manifest foregroundServiceType|specialUse + PROPERTY_SPECIAL_USE_FGS_SUBTYPE meta-data; runtime mask can then be just the specialUse bit"
  - "secure keyguard (locksettings get-disabled=false) blocks remote unlock — 'running service while locked' preconditions are only reachable on builds that already survive locked background starts; plan verify order accordingly"
  - "WorkManager periodic workers fire ~immediately on first schedule after install — good for keepalive coverage but expect a worker run during the same logcat window as the update test"
  - "phone-watchdog.service+.timer on idc03 must BOTH be stopped to isolate a Termux-takeover test; its escalation re-injects 'bash ~/start-all.sh' ~2min after force-stop and recovers the stack unattended"
