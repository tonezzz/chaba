# Dispatch outcome — honor-app-launch-exemption-not-reaching-2322db

Date: 2026-12-21 · Executor: devin on idc02 · Card: OPS-2897
Parent: phone-watchdog-v36-exemption-final-verify / phone-watchdog-v34-termux-flash-regression

## Result

Read-only device investigation COMPLETE. The card's premise — that Tony's
"App launch > Manage manually" choice fails to reach
`CachedFreezerManager.mExemptPkgList` — is resolved: **the setting works
fine; it lands in a different store, and the list it was expected to
reach feeds a freezer that is disabled on this device.** No reboot,
force-stop, or settings mutation can add com.termux to mExemptPkgList —
the list is a Honor/cloud-curated policy config with no user-writable
path — and none is needed, because the real Honor freezer already sees
the user's choice via `isNeverOptimize`. No board request raised (there
is nothing to approve).

## What was found (full trail: docs/ssot/jobs/infrastructure/2026-12-21-honor-app-launch-exemption-store.yml)

1. **'App launch' persistence store (task 1):** Settings > Battery > App
   launch writes per-app `HwAppStartupSetting` records via the
   `multi_task` binder (`IMultiTaskManagerService`, system_server,
   services-magic.jar `com.android.server.mtm.*`). Cached on disk at
   `/data/system/appstart/appstart_cached_setting.list`
   (`HsmDataCache`/`CacheFileOper`); authoritative store is HSM =
   `com.hihonor.systemmanager`, re-synced when
   `persist.sys.appstart.sync=true`. powergenie reads it via
   `AppAwareAdapter.getAppOptimizeType` → reflective
   `retrieveAppStartupPackages` → `ApplistMgr.loadOptimizeAppsNew` →
   `mNeverOptimizeApps`/`mAlwaysOptimizeApps`/`mSmartOptimizeApps`.
   **Live-verified: com.termux IS in mNeverOptimizeApps and
   mStandbyUnprotectedApps** — the "All 3 ON" choice persisted and
   reached powergenie. Of the 39 mExemptPkgList entries, only 4 are
   installed (all Honor system apps); 35 are uninstalled partner apps —
   the list is Honor's curated whitelist, not user settings.

2. **mExemptPkgList source + trigger (task 2):** single writer
   `CachedFreezerManager.handleConfigUpdate()` →
   `IPolicy.getConfigArray("LIST_APP_EXEMPT_GOOGLE_FRZ_WHITELIST","ADD")`
   → `ConfigUpdateManager` parses `pg_config_list.xml` (local HAware.apk
   asset vs Honor cloud push vs COTA, newest version wins). Refreshes
   on config-update actions (+1s) and ~30s post-boot — not boot-only —
   but only on Honor config pushes; **no user/adb trigger exists**.

3. **The list is moot anyway (task 3/4):** mExemptPkgList only feeds
   `notifyGoogleKeepAlive` → `pgUpdateAppFreezeState` → AOSP
   CachedAppOptimizer — which is **disabled** on this device
   (`use_freezer=false`, `Apps frozen: 0`,
   `settings global cached_apps_freezer=disabled`). The freezer that
   actually engages is Honor's `HnFreezerController` via powergenie
   hibernation — observed live freeze/unfreeze flapping on uid 10218
   (termux shared UID) 07:58–08:00 +07. That path consults
   `ApplistMgr.isFrzWhitelistByUser` = `mNeverOptimizeApps.contains(pkg)`
   — **com.termux already qualifies** (except power modes 1/4). So the
   exemption the card hunted was never the missing piece; whatever still
   freezes termux bypasses `isFrzWhitelistByUser` (candidate: non-key-
   process `controlNonKeyProcess` freeze of the UID's bash/python/sshd
   children, or whole-UID-cgroup freeze keyed on UID not package).

## Consequence for phone-watchdog-v34-termux-flash-regression

- The v3.5 in-use gate remains the durable fix (spec item: exemption
  cannot be made to land → gate stays, card closes with conclusion).
- Retarget the exemption hunt: investigate which Honor freeze path
  ignores `isFrzWhitelistByUser` for uid 10218, not CachedFreezerManager.

## How to verify

- `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys
  powergenius -a"'` → CachedFreezerManager.mExemptPkgList (39, no
  com.termux) vs ApplistMgr.mNeverOptimizeApps (com.termux present).
- `dumpsys activity` → CachedAppOptimizer `use_freezer=false`.
- `logcat -d -b all | grep HnFreezerController` → freeze/unfreeze events
  tagged by uid; uid 10218 = com.termux{,.api,.boot}.
- Decompile evidence: classes cited above in HAware.apk
  (com.hihonor.powergenie), services-magic.jar (com.android.server.mtm/
  am), services.jar (com.android.server.pg/ams).

spec_coverage:
  - item: "Find where MagicOS 9 persists the per-app 'App launch > Manage manually' choice (dumpsys/settings/appops) and compare a known-exempt app vs com.termux"
    status: done
    note: "Store identified end-to-end (multi_task svc -> /data/system/appstart/appstart_cached_setting.list <- HSM); com.termux verified IN mNeverOptimizeApps — setting landed; mExemptPkgList members are uninstalled partner apps, different store entirely. See trail yml finding_1."
  - item: "Determine what populates mExemptPkgList and the required trigger (reboot/force-stop/screen cycle/boot-only read)"
    status: done
    note: "Single writer handleConfigUpdate <- IPolicy.getConfigArray(LIST_APP_EXEMPT_GOOGLE_FRZ_WHITELIST,ADD) <- pg_config_list.xml (local/cloud/COTA). Refreshes on config-update actions + ~30s post-boot; no user trigger exists. See trail yml finding_2."
  - item: "If a non-destructive trigger exists, document the exact command; if only reboot/mutation works, STOP and raise a board request"
    status: done
    note: "Neither branch applies: no trigger exists AND none is needed — the list feeds the disabled Google freezer (use_freezer=false); real Honor freezer already honors the user setting via isFrzWhitelistByUser. No board request raised; rationale documented on card + trail yml finding_3/4."
  - item: "Outcome feeds phone-watchdog-v34-termux-flash-regression: exemption lands -> probe mode; else v3.5 in-use gate stays durable fix, card closes with conclusion documented"
    status: done
    note: "Conclusion documented: exemption cannot land (unreachable + moot); v3.5 in-use gate stays durable; new retarget lead for v34 recorded on card comms + trail yml."

lessons:
  - "Honor 'App launch' settings live in the appstart/HSM store (multi_task svc -> /data/system/appstart/appstart_cached_setting.list), surfaced in powergenie as mNeverOptimizeApps — NOT in CachedFreezerManager.mExemptPkgList, which is a separate Honor-curated pg_config_list.xml whitelist."
  - "CachedFreezerManager.mExemptPkgList feeds ONLY the Google CachedAppOptimizer keepalive — on MagicOS 9 that freezer is disabled (use_freezer=false); the live freezer is HnFreezerController via powergenie hibernation, gated by isFrzWhitelistByUser (= neverOptimize list)."
  - "powergenie dumpsys 'PGMODULE' sections are the cheap way to compare stores: ApplistMgr (user optimize lists) vs CachedFreezerManager (config whitelist) are adjacent but unrelated."
  - "system_server dumps like 'dumpsys multi_task' silently return empty for shell uid 2000 (dump() requires callingUid<=1000) — verify via the consumer (powergenie lists) instead of the producer dump."
  - "adb shell can't read /data/user_de/0/com.hihonor.powergenie or /data/system/appstart — but persist.sys.appstart.sync=false is a readable proxy that the appstart cache is populated."
