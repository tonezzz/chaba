# Dispatch outcome — chaba-phone-merge-fix-app-update-surviva-670a00 (attempt 2)

Date: 2026-12-25 ~14:20 +07 · Host: mn01 (dispatch), work on tony-omen (build) + idc03 (adb)

## Result: DONE — fix is on canonical main AND device-verified live

**The merge this card asked for already happened through another route.**
`origin/main` advanced `d815bc5 → 9a1e2cb` (branch `dispatch/20261225-persona-consolidation`,
landed 11:08) which merged the persona line *including* the survival fix:
`7eecd85` merged `fix/app-update-survival-persona` tip `edc29a3`
(keepalive `7078af4` + specialUse `edc29a3`) into persona-icon-menu-v2,
then the consolidation commits carried it onto main.

Verified on `origin/main@9a1e2cb` (tony-omen `~/chaba-phone`):
- `ChabaService.kt`: API34+ candidates = `fgTypeMask(), MICROPHONE, SPECIAL_USE`
- `AndroidManifest.xml`: `FOREGROUND_SERVICE_SPECIAL_USE`,
  `foregroundServiceType="microphone|camera|location|specialUse"`,
  `PROPERTY_SPECIAL_USE_FGS_SUBTYPE="chaba_device_agent"`,
  `KeepAliveInitializer` + `DcimSyncInitializer` meta-data,
  `WorkManagerInitializer` correctly removed (ChabaApp = Configuration.Provider)
- `agent/KeepAliveWorker.kt` present

**Build + device verify (DONE-WHEN, literal):**
- Fresh worktree `tony-omen:~/chaba-phone-mainverify` @ `9a1e2cb` (detached):
  `JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug` →
  BUILD SUCCESSFUL (47s). APK `dev.chaba.phone.debug` **vc98/0.9.98+9a1e2cb**
  (versionCode = gitCommitCount 98 > phone's vc86 → clean upgrade, no offset needed).
- `adb install -r` on the locked Honor (idc03, 100.92.65.6:43931): **Success** ×2.
- Post-update dumpsys: `ChabaService isForeground=true foregroundId=42 types=0x40000000`
  — the specialUse type, exactly the done-when. Logcat shows the full fallback
  sequence: `mask=0xc8 FAILED → mask=0x80 FAILED → specialUse → serviceType:1073741824`,
  BootReceiver restart via `MY_PACKAGE_REPLACED`, all agents started.

**Nothing left to push** — the fix commits' content is already on `origin/main`;
the staged branches (`fix/app-update-survival{,-main-build,-persona}` on omen,
never pushed) are redundant and were left in place. This also closes the
spec-gap card's three remainder items (push / canonical-branch presence /
device install-verify).

Trail doc updated: `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
(new `rerun_20261225_140319:` section with full evidence).

## Caveats / notes for the board

- Phone previously ran `vc86/0.9.82+2495a27` (verify branch
  `verify/20261225-outbox-on-vc85`) which contained the fix but is **not** in
  main. My install put pure canonical main on the device — the outbox
  store-and-forward experiment is no longer on the phone. If it's meant to
  ship it needs its own merge card.
- `ControlAgent` logs `Expected HTTP 101 / 404` ~every 4s post-restart —
  ws-control endpoint may have drifted on main; phone-cmd push path fine.
- Cosmetic: main's `KeepAliveWorker.kt` KDoc says "typeless-FGS fallback"
  (persona-line wording; the disproven mask0 name). Main-line `e0291e3` had
  the corrected "specialUse-FGS" wording. Comment-only.
- First `install -r` onto the force-stopped app did NOT auto-restart it
  (stopped apps don't get `MY_PACKAGE_REPLACED`) — expected Android behavior;
  the verified path needs a live process, which the second install exercised.

## How to verify

```
ssh tony-omen 'cd ~/chaba-phone && git log origin/main --oneline -8'
ssh tony-omen 'cd ~/chaba-phone && git show origin/main:app/src/main/AndroidManifest.xml | grep -i specialuse'
ssh idc03 '~/platform-tools/adb shell dumpsys package dev.chaba.phone.debug | grep versionCode'
ssh idc03 '~/platform-tools/adb shell dumpsys activity services dev.chaba.phone.debug | grep -E "isForeground|types=0x"'
# expect: versionCode=98, isForeground=true ... types=0x40000000
```

spec_coverage:
  - item: "merge/cherry-pick 0aec802+77bd33f onto the canonical main line (decide whether persona-icon-menu-v2 merges first or rebase onto main@4af65f9+)"
    status: done
    note: "Moot — persona-consolidation merged persona-v2 (incl. fix via edc29a3) into main@9a1e2cb; fix content verified present on origin/main"
  - item: "resolve any drift in ChabaService.kt/AndroidManifest.xml"
    status: done
    note: "No drift remained to resolve — consolidation already reconciled; candidates + manifest verified on origin/main"
  - item: "build with JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug"
    status: done
    note: "BUILD SUCCESSFUL on tony-omen ~/chaba-phone-mainverify @9a1e2cb → vc98/0.9.98+9a1e2cb APK"
  - item: "push per repo convention"
    status: done
    note: "Nothing to push — fix content already on origin/main; staged fix branches superseded (noted in trail doc)"
  - item: "DONE-WHEN: fix commits present on the canonical branch"
    status: done
    note: "origin/main@9a1e2cb contains KeepAliveWorker.kt + specialUse service/manifest (content-equivalent to 0aec802+77bd33f via edc29a3/7078af4)"
  - item: "DONE-WHEN: debug APK built from it installs cleanly (adb install -r on the locked phone keeps isForeground types=0x40000000 after update)"
    status: done
    note: "install -r Success ×2 on locked Honor; post-update dumpsys isForeground=true types=0x40000000; logcat shows mask 0xc8/0x80 fail → specialUse fallback"

lessons:
  - "chaba-phone fix landing can happen via sibling merges: always `git fetch` + check `git merge-base --is-ancestor` / file presence on origin/main before preparing another cherry-pick — this card's work was already done by persona-consolidation."
  - "adb install -r force-stops the app (installPackageLI) — a stopped app does NOT auto-restart on MY_PACKAGE_REPLACED; the OPS-3125 verify path needs a live process, so launch once (monkey -p <pkg> -c LAUNCHER 1) before the measured reinstall."
  - "Debug applicationId is dev.chaba.phone.debug but classes live in dev.chaba.phone — `am start -n pkg/.MainActivity` fails; use monkey or the resolved component dev.chaba.phone.debug/dev.chaba.phone.MainActivity."
  - "versionCode=gitCommitCount(+VERSION_OFFSET): canonical main builds now number ~vc98 — always higher than phone verify builds, so no -d or offset juggling needed for install -r."
