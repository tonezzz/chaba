# Dispatch outcome — chaba-phone-agent-survives-app-update (OPS-3125)

## Result: FIX SHIPPED + mechanism verified live; done-when blocked mid-verify by a second platform wall and a phone outage

### What changed (chaba-phone repo, tony-omen:~/chaba-phone main)

- **`0df240e` fix(service): restart ChabaService on MY_PACKAGE_REPLACED** — the card's suggested fix, verbatim pattern:
  - `BootReceiver.kt` now handles `Intent.ACTION_MY_PACKAGE_REPLACED` alongside `BOOT_COMPLETED` → `ContextCompat.startForegroundService(ChabaService)`, wrapped in try/catch.
  - `AndroidManifest.xml` adds the action to the existing `exported=false` receiver (system delivery — no export needed).
- Sibling dispatch (card `chaba-app-v0-2-battery-exemption-honor-a-a9b500`) landed **`5b3a6d0`** minutes later — degrade `startForeground` type mask (full→mic→untyped) + `START_NOT_STICKY` instead of crash-looping. Complementary, same problem from its soak side. Both commits are on omen `main`, unpushed (dispatch rule: no push).
- Experiment branch **`fix/fgs-typeless-mask0` @`abab93b`** (on top of 5b3a6d0): adds explicit type mask `0` (typeless FGS) as a 4th `startForeground` candidate — built, staged at `idc03:/tmp/app-debug-mask0.apk`, device test pending phone recovery.

### Verified live on the locked phone (adb via idc03, screen KEYCODE_SLEEP'd)

1. `adb install -r` vc8→(kill)→**`Start proc ... for broadcast {BootReceiver}` at +0.7s** — MY_PACKAGE_REPLACED delivered on a locked device. ✅
2. `Background started FGS: Allowed ... code:SYSTEM_ALERT_WINDOW_PERMISSION` — the OPS-3121 appops grant permits the background FGS start. ✅
3. **Wall found:** `startForeground` with mic type is denied from background on API34/targetSdk34 — `SecurityException ... must be in the eligible state/exemptions`. ALL variants fail: full mask 0xc8, mic-only 0x80, and 2-arg untyped (which resolves manifest types). vc8 crash-looped (RuntimeException→restart backoff); vc9 degrades cleanly but agents never start (early return) → service record exists, no PhoneCmdAgent.
4. Phone degraded ~10:49 then went dark (adb flapping dead/alive on same TLS port = not a reboot; watchdog injected start-all.sh 10:53; silent since 11:01, daemon alive). mask0 APK is staged for the next window.

### Spec coverage

spec_coverage:
  - item: "add a BroadcastReceiver for android.intent.action.MY_PACKAGE_REPLACED (exported=false fine) that startForegroundService()s ChabaService, same pattern as BootReceiver.kt"
    status: done
    note: "0df240e on omen main — BootReceiver handles BOOT_COMPLETED+MY_PACKAGE_REPLACED; verified delivered on locked install -r (Start proc for broadcast + FGS-start Allowed via SYSTEM_ALERT_WINDOW)"
  - item: "DONE-WHEN: install -r a new debug APK over a running service on the locked phone and confirm PhoneCmdAgent answers phone-cmd: status within ~2min without touching the phone"
    status: partial
    note: "install -r + locked-screen restart path verified through broadcast delivery and FGS-start permission, but ChabaService cannot obtain a mic-type FGS from background on API34 (eligible-state wall) — vc9 leaves agents unstarted; mask=0 typeless-FGS candidate built+committed (abab93b) and staged, untested because phone went offline ~10:50"
  - item: "Alternative/complement: JobScheduler periodic keepalive or WorkManager"
    status: not-done
    note: "not needed yet — receiver path is correct; revisit only if mask=0 also fails (a typeless FGS may make keepalive moot for the phone-cmd channel)"

### How to verify / continue

- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-app-update-survival.yml`
- When chaba-phone is back on tailnet (adb `100.92.65.6:39493` via idc03):
  1. `adb -s 100.92.65.6:39493 install -r /tmp/app-debug-mask0.apk` on the locked phone.
  2. `dumpsys activity services dev.chaba.phone.debug` — expect `isForeground=true` (types may be 0x0) and `logcat | grep ChabaService` for `startForeground mask=0x0` success + `PhoneCmdAgent`/`agent loop start`.
  3. For phone-cmd takeover: `am force-stop com.termux`, post `phone-cmd: status` on `honor-phone-devnest-edge-eval`, expect `[chaba-phone] phone-cmd` answer ≤~3min, then `phone-cmd: revive` to restore Termux.
- If mask=0 fails too: remaining options are degraded-agent mode (start agents without FGS — process is cached-killable but often survives) or an eligible-state trigger; coordinate with the sibling card which owns ChabaService.kt momentum.

lessons:
  - "any build.gradle.kts edit on tony-omen forces Kotlin-DSL recompile which crashes on Java 25 — always JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug"
  - "2-arg startForeground() is NOT typeless on API34 — it resolves manifest foregroundServiceType; only an explicit mask (e.g. 0) escapes while-in-use type checks"
  - "SYSTEM_ALERT_WINDOW appops exempts the background startForegroundService CALL but not FGS while-in-use type eligibility — mic/camera/location types still need eligible state"
  - "install -r on this phone can be followed by PackageInstaller auto-launching MainActivity — that masks whether a broadcast receiver did the restart; adb install -r (no UI) is the clean test"
  - "chaba-phone and sibling dispatches share tony-omen:~/chaba-phone — use git worktrees for experiments; commits land on shared main unpushed"
