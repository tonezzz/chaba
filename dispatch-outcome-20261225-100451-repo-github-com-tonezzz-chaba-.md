# dispatch outcome — chaba-phone-merge-fix-app-update-surviva-670a00

Task 20261225-100451 (idc02). Fourth dispatch on this card. Trail:
`docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
(rerun_20261225_100451 section has full detail).

## What changed since last run

- **origin/main moved**: 9c5f7c6 → d815bc5 (5 sherpa-onnx wake-word commits,
  vc19/0.9.3). Tony's approved "FF main to e64f163" went stale — e64f163
  diverged (conflict in app/build.gradle.kts).
- **The phone came back and had regressed**: it now runs
  vc76/0.9.73+72cfe03 — persona-icon-menu-v2 local tip +1 — with NO
  survival fix (no KeepAliveWorker, no specialUse). OPS-3125 was
  live-regressed on device.
- Persona line advanced on omen: persona-v2 local tip = 72cfe03, 6 commits
  ahead of stale origin (0b3f671); dell's copy still at 0b3f671.

## What I did

1. **Rebased `fix/app-update-survival-main` onto new origin/main**
   (tony-dell `~/CascadeProjects/chaba-phone-updfix-main`): e64f163 →
   **e0291e3** (d815bc5 + 5 fix commits). One conflict (versionCode block)
   resolved to vc71/0.9.71 keeping main's `ndk abiFilters arm64-v8a`.
   FF-able again. `assembleDebug` SUCCESS on omen (vc71 APK, 105MB).
2. **Re-based the persona port onto the new persona tip**: rebased
   `fix/app-update-survival-persona` onto 72cfe03 → **edc29a3**
   (7078af4 keepalive + edc29a3 specialUse, clean rebase). Transferred to
   tony-dell via git bundle (force-update 9d720c5 → edc29a3). FF-able
   onto origin persona-v2.
3. **Built + installed + verified on the phone** (the DONE-WHEN device
   half): persona-fix APK needed `-PVERSION_OFFSET=4` (git-derived vc75
   < phone's vc76 which used offset 3) → **vc79/0.9.75+edc29a3**.
   `adb install -r` SUCCESS (vc76→vc79 upgrade, no -d needed), then
   dumpsys shows `ChabaService isForeground=true types=0x40000000`
   (specialUse) on the locked phone. **Left installed** — it is the
   persona line + fix, strictly better than the regressed vc76; no
   restore needed. Killed the stale watcher v2 on idc03 first to avoid a
   dual-actor race (it was polling for the old endpoints; phone's adb
   port had rotated to :43931).
4. **Landing still needs operator** — no `DISPATCH_GUARD_ALLOW` /
   `approved-push` marker again this session, so all `git push` forms are
   guard-blocked. Exact commands in the trail doc:
   `git push origin fix/app-update-survival-main:main` and
   `git push origin fix/app-update-survival-persona:dispatch/20261223-persona-icon-menu-v2`
   (both FF; second also lands 6 unpushed persona commits thru 72cfe03).

## Verification

- `git merge-base --is-ancestor origin/main e0291e3` → FF-able; same for
  persona branch vs origin persona-v2.
- Merged manifests verified on both branches (SPECIAL_USE perm,
  `foregroundServiceType="...|specialUse"`, subtype property,
  KeepAlive+WorkManager initializer meta-data).
- assembleDebug SUCCESS ×2 on tony-omen (JDK 17).
- On-device: `adb install -r` clean, `dumpsys activity services` →
  `isForeground=true foregroundId=42 types=0x40000000`.

spec_coverage:
  - item: "merge/cherry-pick 0aec802+77bd33f onto the canonical main line"
    status: done
    note: "rebased onto moved origin/main d815bc5 -> fix/app-update-survival-main @ e0291e3 on tony-dell; FF-able, awaiting operator push (guard-blocked)"
  - item: "decide whether persona-icon-menu-v2 merges first or rebase onto main"
    status: done
    note: "prior run chose cherry-pick (6 real conflicts persona->main); kept — plus persona port re-based onto new tip 72cfe03 as fix/app-update-survival-persona @ edc29a3"
  - item: "resolve any drift in ChabaService.kt/AndroidManifest.xml"
    status: done
    note: "rebase conflict was app/build.gradle.kts versionCode only; ChabaService candidates + manifest verified intact on both branches"
  - item: "build with JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug"
    status: done
    note: "assembleDebug SUCCESS on omen for both branches (mainfix vc71, persona-fix vc79/-PVERSION_OFFSET=4)"
  - item: "push per repo convention"
    status: not-done
    note: "dispatch-guard blocks all git push; no DISPATCH_GUARD_ALLOW/approved-push this session — operator landing requested with exact commands (same as prior 3 runs)"
  - item: "DONE-WHEN: fix commits present on the canonical branch"
    status: partial
    note: "present on delivery branches on tony-dell (e0291e3, edc29a3), not yet on origin refs — needs the operator push"
  - item: "DONE-WHEN: debug APK installs cleanly, isForeground types=0x40000000 after update"
    status: done
    note: "vc79/0.9.75+edc29a3 (persona-v2+fix) installed over vc76 on locked phone; dumpsys isForeground=true types=0x40000000; left installed as desired end state"

lessons:
  - "chaba-phone persona line versions by gitCommitCount + optional -PVERSION_OFFSET gradle prop; phone build used offset 3 (vc76@count73) — a bare rebuild can be a LOWER versionCode than the installed build and fail install -r with VERSION_DOWNGRADE; check `git rev-list --count HEAD` vs device versionCode first"
  - "phone's adb endpoint rotates (wireless-debug port); watcher fallback lists go stale — `adb mdns services` + `adb devices` state check is the reliable discovery"
  - "two actors on one adb device race: kill the armed watcher before running a manual install-verify"
  - "origin/main on chaba-phone moved under the card (sherpa wake-word) — re-check `git fetch` + merge-base ancestry before assuming a prior FF plan still holds"
  - "the phone self-updates to the newest persona-line build — any unmerged fix on that line silently regresses on-device; verify what's actually installed (`dumpsys package` versionName embeds the git sha) before planning the verify target"
