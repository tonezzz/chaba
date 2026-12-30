# Dispatch outcome — chaba-phone-hands-off-revival (OPS-3119)

## What changed

**chaba-phone repo** (`~/chaba-phone`, local `main`, commit `e7de017`, NOT pushed — repo convention is local-ahead commits; the OPS-3032 session's uncommitted v0.7.0 work was left untouched and uncommitted):

- `PhoneCmdAgent.kt`: new `revive` / `termux_up` / `termux` phone-cmd verbs → `revive()` fires `DeviceOps.reviveTermux()` then polls 127.0.0.1:8000 and :8022 every 2s for 55s, reporting the result to OPS-0061 card comms like other phone-cmd output.
- `DeviceOps.kt`: `reviveTermux()` fires launch intents in spec order — `getLaunchIntentForPackage("com.termux")` (TermuxActivity), explicit `com.termux/.app.TermuxActivity`, `com.termux.widget/...TermuxLaunchShortcutActivity` (best-effort; real shortcuts need the device-local token), `com.termux.service.TermuxService` probe — each attempt reported `sent/not-found/denied/fail`.
- Auto-revive: takeover engages only when BOTH ports refuse connections (a CachedFreezer freeze still completes TCP handshakes → cannot misfire). Dead stack >3min → one revive, then max once per 30min, each logged to card comms.
- `AndroidManifest.xml`: `SYSTEM_ALERT_WINDOW` (Android 10+ silently drops background activity starts without the "Display over other apps" app-op — Tony grants once) + `<queries>` for com.termux/com.termux.widget (Android 11+ visibility).

**chaba worktree** (this branch, commit `82fcbaeb59b`):
- `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-hands-off-revival.yml` — full trail: incident recap, per-item findings, pending Tony actions.
- `docs/kb/android-honor-freezer-recovery.md` — new section documenting the dead-Termux layer + revive verb + the unverified ~/.bashrc caveat.

## Findings per work item

1. **Native revive verb** — DONE (code). Whether `~/start-all.sh` auto-runs on Termux session start is UNVERIFIED (phone offline all session); revive detects the dead-after-55s case and its report instructs one manual `bash ~/start-all.sh`. On-device follow-up command is in the trail doc.
2. **Wireless debugging persistence** — NOT TESTED; needs Tony (Developer options toggle + reboot). Board request `wireless-debugging-persistence-test-need-4d9ac9` raised with options.
3. **Termux:Boot gap** — DIAGNOSED: two consecutive FBE-gated mornings; 12-22 unlock→stack-up in ~40s worked, 12-23 unlock→stack dead >2.5h. BOOT_COMPLETED post-FBE delivery is best-effort on Android 12+/MagicOS — effectively an open-once requirement. Per spec: **the revive verb IS the fix for this layer.**
4. **Redundancy** — kept: watchdog adb poke (freeze) + native revive (dead-Termux) cover disjoint failure modes; takeover-vs-freeze discrimination is exact.

## Verification

- `JAVA_HOME=~/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug` → rc=0, `app-debug.apk` built 09:18 (includes revive).
- Live kill+revive test NOT run — phone offline on tailnet entire session (last seen ~09:12; watchdog `tailnet_up=no`, `ep=none`). When it returns: `phone-cmd: revive` on OPS-0061, or force-stop com.termux via adb, expect sshd:8022 + 5 svc.sh services <60s.

## Pending Tony actions (also on card request)

1. Grant Chaba App "Display over other apps" once — required for background revive launches.
2. Wireless-debugging persistence test at a convenient reboot.
3. Optional: verify/add `~/start-all.sh` hook to `~/.bashrc` on-device.

spec_coverage:
  - item: "1. NATIVE REVIVE VERB — PhoneCmdAgent revive/termux_up firing Termux launch intents + bashrc/start-all.sh verification"
    status: partial
    note: "verb implemented + built (e7de017); ~/.bashrc hook unverifiable — phone offline; fallback documented + auto-detect in revive output"
  - item: "2. WIRELESS DEBUGGING PERSISTENCE TEST — Tony enables once, reboot, verify adbd TLS returns without re-pairing"
    status: not-done
    note: "requires Tony physical action; board request raised (4d9ac9)"
  - item: "3. TERMUX:BOOT GAP — determine why 00-start.sh did not run post-unlock"
    status: done
    note: "diagnosed: FBE-gated BOOT_COMPLETED delivery is best-effort post-unlock on MagicOS 9; revive verb declared the fix (trail doc item3)"
  - item: "4. REDUNDANCY — keep watchdog adb poke AND native revive"
    status: done
    note: "both paths live; disjoint failure modes documented"
  - item: "VERIFY — kill Termux remotely, trigger revive via board comm, confirm sshd:8022 + 5 svc.sh <60s"
    status: not-done
    note: "blocked: phone offline on tailnet all session; APK built, test procedure documented"

lessons:
  - "takeover probe design is freeze-safe by accident of TCP semantics: a cgroup-frozen app still completes handshakes, so connect()-based liveness only trips on genuinely dead processes — reuse that for any 'is it dead vs frozen' gate"
  - "background startActivity from an FGS is silently dropped on Android 10+ without SYSTEM_ALERT_WINDOW — always pair revive-style verbs with the overlay app-op or they no-op with no exception"
  - "Android 11+ package visibility: getLaunchIntentForPackage returns null for unqueried packages — add <queries> before trusting 'package missing'"
  - "Termux:Boot post-FBE-unlock delivery is best-effort (worked 12-22, failed 12-23) — treat first-unlock as necessary but not sufficient; a native-app revive path is the reliable layer"
