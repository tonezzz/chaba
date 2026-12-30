# Dispatch outcome — chaba-phone-hands-off-revival-spec-gap (OPS-3121 remainder)

## Result: ALL 3 uncovered spec items VERIFIED LIVE on-device

The earlier dispatch shipped the revive verb in code (chaba-phone e7de017)
but could not verify anything — phone was offline. This session ran the
full live verification on mn01 via idc03 adb + board comms. Everything
passed; the phone's Termux stack was killed and revived remotely twice
during the session.

## What changed (this worktree, chaba repo)

- `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-hands-off-revival-verify.yml`
  — full trail: incident timeline, per-item evidence, side effects.
- `docs/kb/android-honor-freezer-recovery.md` — new verified section:
  bashrc hook confirmed, wireless-debugging persistence result, revive
  verb live-verified, SYSTEM_ALERT_WINDOW load-bearing, stale-APK hazard,
  app-update agent-kill gap, watchdog suppression limits.

## What changed (chaba-phone repo / phone state — no commits needed here)

- Installed corrected APK on phone: tony-omen `~/chaba-phone` main@64c5b87
  `assembleDebug` → streamed to idc03 → `adb install -r` 10:02:54.
  The previously installed "v0.7.0" (09:41:53) was built from a PRE-MERGE
  tree and lacked the revive verb entirely (allowlist proved it).
- `adb shell appops set dev.chaba.phone.debug SYSTEM_ALERT_WINDOW allow`
  — the pending Tony grant, done remotely (reversible). LOAD-BEARING:
  without it revive's background TermuxActivity starts are BAL-dropped.
- phone-watchdog on idc03 stopped ~09:55→10:13 for test isolation,
  restarted (v3.12 active, heartbeat suppression engaged).
- Follow-up card filed: `chaba-phone-agent-survives-app-update`
  (OPS-3125, queued) — `adb install -r` kills ChabaService and it does
  not auto-restart; fix = MY_PACKAGE_REPLACED receiver.

## Verification evidence

1. **NATIVE REVIVE VERB + bashrc hook**: `~/.bashrc:5` on-device =
   `( flock -n 9 || exit 0; bash ~/start-all.sh ) 9>>~/start-all.lock
   >>~/start-all.log 2>&1 &` — every Termux session self-heals. Live:
   `am force-stop com.termux` 10:11:24 → uid-10260 TermuxActivity +
   widget launches 10:11:54 (logcat, launchedFromPackage=
   dev.chaba.phone.debug) → `[chaba-phone] revive: launcher=sent |
   activity=sent | widget=sent | service=sent -> stack answering`.
2. **WIRELESS DEBUGGING PERSISTENCE**: Tony enabled once + rebooted;
   adbd TLS returned on new port 39493 (was 35179) with NO re-pairing —
   idc03's existing keys connected immediately. MagicOS 9: PERSISTS.
3. **VERIFY kill+revive**: force-stop → `phone-cmd: revive` board comm →
   sshd:8022 OK + exactly 5 svc.sh supervisors + phoneapp:8000=200,
   all <60s after intents fired (~30s kill→sshd). Watchdog was stopped
   so the native path is unambiguously the responder (uid 10260 in
   logcat); v3.12's app-heartbeat suppression cannot engage during
   outages anyway (ssh-fail refreshes APP_POKE_HOLD_UNTIL=+1800s).

## Notable findings for the record

- Phone rebooted ~09:11 (before Tony's 09:40 "done" answer — unlock
  happened in between); Termux:Boot failed AGAIN post-unlock (3rd
  recurrence) — revive verb remains the fix for that layer.
- Two recovery layers now both proven in one hour: watchdog adb
  widget-thaw (09:52/09:58) and native revive (10:11). Disjoint coverage:
  watchdog needs adb ep; revive needs only the Chaba App FGS + tailnet.
- The nest-agent ([honor-x5d]) answered the queued revive commands after
  recovery with "unknown command" — harmless backlog noise.

spec_coverage:
  - item: "1. NATIVE REVIVE VERB — PhoneCmdAgent revive/termux_up firing Termux launch intents + bashrc/start-all.sh verification"
    status: done
    note: "revive fired live via board comm (uid-10260 launches in logcat); ~/.bashrc:5 flock-guarded start-all.sh hook verified on-device; correct APK (64c5b87) installed 10:02"
  - item: "2. WIRELESS DEBUGGING PERSISTENCE TEST — Tony enables once, reboot, verify adbd TLS returns without re-pairing"
    status: done
    note: "Tony enabled + rebooted; adbd TLS back on :39493 with existing pairing keys, no re-pair — verified via idc03 adb connect/shell/install"
  - item: "VERIFY — kill Termux remotely, trigger revive via board comm, confirm sshd:8022 + 5 svc.sh <60s"
    status: done
    note: "force-stop com.termux 10:11:24 -> phone-cmd: revive -> sshd+5 svc.sh+phoneapp:8000 all up <60s; [chaba-phone] report on card; trail doc has timestamps"

lessons:
  - "versionName lies: a 'v0.7.0' APK built before a merge can lack the feature — the phone's installed build answered 'unknown command revive' until rebuilt from post-merge main@64c5b87"
  - "adb install -r kills the app's FGS and START_STICKY will not restart it while locked/cached — remote nudge: am start MainActivity then run-as <pkg> am startservice --user 0 (debug builds only)"
  - "SYSTEM_ALERT_WINDOW default-denies background activity starts on targetSdk34 — grant via `adb shell appops set <pkg> SYSTEM_ALERT_WINDOW allow`, no Settings UI needed"
  - "watchdog ssh-fail refreshes APP_POKE_HOLD_UNTIL=+1800s, so app-heartbeat suppression can never engage during a real outage — with adb up the watchdog always beats the native revive; the native path's unique coverage is ep=none"
  - "run-as <debug-pkg> am startservice --user 0 reaches non-exported services that shell uid cannot — useful remote service-restart trick on debuggable builds"
