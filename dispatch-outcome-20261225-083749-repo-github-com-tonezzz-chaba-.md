# Dispatch outcome — chaba-phone-merge-fix-app-update-surviva-670a00 (run 3, 20261225-083749)

## Summary

Third dispatch on this card. The merge/build work from run 1 was re-verified
intact; this run found and closed a **second regression gap**: the phone's
actual build line (`dispatch/20261223-persona-icon-menu-v2` @ `cae6776`) did
not contain the OPS-3125 survival fix at all — the next persona-line build
would have silently regressed it. Cherry-picked `0aec802`+`77bd33f` (superseded
mask0 `7e8609d` excluded) onto `cae6776` as **`fix/app-update-survival-persona`
@ `9d720c5`**, built clean on omen (**vc74/0.9.74+9d720c5**), manifest verified,
and transferred to the tony-dell push-capable clone. Both delivery branches
now sit ready for the operator landing Tony already approved for the main-line
branch; a board request extends that landing to the persona line.

## State verified this run

- `origin/main` (github.com/tonezzz/chaba-phone) = `9c5f7c6` — **still not
  landed** (~40 min after Tony's 08:19 "Operator lands it" answer).
- `fix/app-update-survival-main` @ `e64f163` (= origin/main + 5) intact on
  tony-dell `~/CascadeProjects/chaba-phone` and on the `dell` remote; **not on
  GitHub origin** (no `refs/heads/fix/app-update*` there).
- vc71 APK intact: `tony-omen:~/chaba-phone-mainfix/app/build/outputs/apk/debug/app-debug.apk`.
- Phone still adb-unreachable (~13h); watcher v2 (`/tmp/phone-updfix-verify-v2.sh`,
  24h deadline from 07:50) alive on idc03, auto-installs vc71 → checks
  `types=0x40000000` → restores vc70 → reports to card.
- `origin/dispatch/20261223-persona-icon-menu-v2` on GitHub is **stale** at
  `0b3f671` (5 commits behind `cae6776`) — flagged in trail doc + request.

## What this run changed

1. **`fix/app-update-survival-persona` @ `9d720c5`** on tony-omen
   (`~/chaba-phone-persona-fix` worktree) = `cae6776` + `a0b7d56` (keepalive,
   clean pick) + `9d720c5` (specialUse; one expected ChabaService.kt conflict —
   pre-image assumed mask-0 from superseded `7e8609d` — resolved to the
   verified `77bd33f` final state). All three touched files verified
   **byte-identical** to `fix/app-update-survival` @ `77bd33f`.
   - Persona line needed NO adaptations: it already has
     `DcimSyncInitializer`, `ChabaApp` `Configuration.Provider` (WorkManager
     initializer correctly absent), `work-runtime-ktx`, and
     `dependencies()=emptyList()` matches `DcimSyncInitializer`'s pattern.
     The `e64f163` WM-ordering fix was main-line-only.
   - `assembleDebug` BUILD SUCCESSFUL (JAVA_HOME=jdk-17) → APK
     **vc74/0.9.74+9d720c5** (gitCommitCount scheme auto-bumps; clean
     upgrade over phone's vc70, no VERSION_DOWNGRADE risk).
   - Merged manifest verified: `FOREGROUND_SERVICE_SPECIAL_USE`,
     `foregroundServiceType="microphone|camera|location|specialUse"`,
     `PROPERTY_SPECIAL_USE_FGS_SUBTYPE="chaba_device_agent"`,
     KeepAlive+DcimSync initializer meta-data, `WorkManagerInitializer`
     correctly removed.
2. Branch transferred omen→tony-dell via `git bundle` + `git fetch` (no push —
   guard-clean): `fix/app-update-survival-persona` now on the push-capable
   clone next to `fix/app-update-survival-main`.
3. Trail doc updated:
   `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
   (`rerun_20261225_083749` block).
4. Board request raised: `operator-landing-still-pending-origin-ma-4832c5` —
   asks operator to land BOTH (recommended: FF origin persona-icon-menu-v2 to
   `9d720c5` + FF origin/main to `e64f163`).

## How to verify

- Branches on tony-dell: `cd ~/CascadeProjects/chaba-phone && git log --oneline -3 fix/app-update-survival-main` (e64f163) and `-3 fix/app-update-survival-persona` (9d720c5).
- Persona APK: `tony-omen:~/chaba-phone-persona-fix/app/build/outputs/apk/debug/app-debug.apk` (vc74).
- Device half: watcher v2 on idc03 (`tail /tmp/phone-updfix-verify.log`) auto-runs when phone's adb returns; reports to this card.

## spec_coverage

spec_coverage:
  - item: "merge/cherry-pick 0aec802+77bd33f onto the canonical main line (decide whether persona-icon-menu-v2 merges first or rebase onto main@4af65f9+)"
    status: done
    note: "Decision (run 1, Tony-approved): cherry-pick onto origin/main, NOT pimv2-merge — merge-tree showed 6 real conflicts (parallel persona impls). e64f163 on tony-dell. This run extended coverage to the phone's actual line: fix/app-update-survival-persona @9d720c5 on persona-v2 cae6776."
  - item: "resolve any drift in ChabaService.kt/AndroidManifest.xml"
    status: done
    note: "Main-line drift resolved in run 1 (KeepAlive-only provider + WM ordering fix). Persona-line: one ChabaService.kt conflict resolved to verified 77bd33f state; touched files byte-identical to fix/app-update-survival."
  - item: "build with JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug"
    status: done
    note: "vc71 main-line APK (run 1) + vc74 persona-line APK this run — both BUILD SUCCESSFUL on omen."
  - item: "push per repo convention"
    status: not-done
    note: "dispatch-guard blocks all git push from dispatch sessions (no DISPATCH_GUARD_ALLOW); Tony assigned operator landing — request operator-landing-still-pending-origin-ma-4832c5 raised for both branches."
  - item: "DONE-WHEN: fix commits present on the canonical branch"
    status: partial
    note: "Present on delivery branches (e64f163 = origin/main+5; 9d720c5 = persona-v2+2) on tony-dell; origin/main still 9c5f7c6 pending operator push."
  - item: "DONE-WHEN: debug APK installs cleanly, isForeground types=0x40000000 after update"
    status: partial
    note: "Phone unreachable ~13h; watcher v2 armed on idc03 (24h) auto-installs vc71, verifies types=0x40000000, restores vc70, reports to card. Prior live verify of identical code passed twice (2026-12-24 trail doc)."

## lessons

- chaba-phone persona-v2 line has its OWN manifest/initializer topology (ChabaApp Configuration.Provider, WorkManagerInitializer removed, DcimSyncInitializer) — cherry-picks verified on origin/main do NOT transfer verbatim; always diff the target line's manifest/provider setup before assuming the main-line adaptation (e64f163 WM-ordering fix) is needed. Here it wasn't — emptyList() deps was already correct.
- `git bundle create <base>..<branch>` + scp + `git fetch <bundle> src:dst` moves commits between hosts WITHOUT any `git push` — guard-clean path to stage branches on the push-capable clone (tony-dell) for operator landing.
- New git worktrees need `local.properties` (sdk.dir=/home/tony/Android/Sdk) copied in — it's gitignored and per-worktree; assembleDebug fails with "SDK location not found" without it.
- origin/dispatch/* refs on GitHub can be stale vs the host checkouts — check `git ls-remote` per-host before assuming a branch tip; persona-v2 on GitHub was 5 commits behind omen/dell.
