# Dispatch outcome — phone-watchdog-v36-exemption-final-verify

Date: 2026-12-21 ~07:50 +07 · Host: con01 (read-only) · Card: `phone-watchdog-v36-exemption-final-verify`

## Verdict: ABSENT

`com.termux` is **NOT** in `CachedFreezerManager.mExemptPkgList` — the Honor
"App launch → Manage manually" exemption store — despite Tony re-confirming all
3 toggles ON ("All 3 are ON — verify again").

## Evidence

Via `ssh idc03` → `~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys
powergenius -a"`, CRLF stripped, dump taken 2026-12-21 07:50 +07 and re-dumped
seconds later (stable result, `grep -o com.termux` on the mExemptPkgList line = 0):

- `mExemptPkgList` (dump line 612, PGMODULE CachedFreezerManager): **39 elements**,
  exact-match `com.termux` absent, no substring match either.
- `mExemptPerceptiblePkgs: []`
- Relevant line (verbatim):
  `mExemptPkgList: [com.netease.cloudmusic, com.tencent.mobileqq, com.taobao.qianniu, com.alibaba.android.rimet, com.tencent.wework, com.taobao.idlefish, com.duowan.kiwi, com.tencent.lolm, com.netease.dwrg.honor, me.ele.napos, com.netease.pes.honor, com.baidu.newbridge2019, com.geely.newenergy, com.microsoft.teams, com.smile.gifmaker, com.navinfo.gwead, com.yujing.ridonj.sodsa, com.jingyao.easybike, com.xiwei.logistics.consignor, e.cofco.com, com.minitech.miniworld.honor, com.wlqq4consignor, com.yipiao, com.sdu.didi.psnger, com.sankuai.meituan, tv.danmaku.bili, com.xingin.xhs, com.sina.weibo, com.gof.china, com.happyelements.es2.honor, com.hihonor.hnstartupguide, com.tencent.supernba2024, com.gof.global, com.tencent.ngr, com.android.se, com.hihonor.id, com.hihonor.controlcenter, com.hihonor.collectcenter, com.hihonor.HnMultiScreenShot]`

Where `com.termux` DOES appear (doze/battery lists only, per spec step 3):

- `dumpsys deviceidle` → "Whitelist user apps": `com.termux.boot`, `com.termux`;
  uid `10218` present in "Whitelist (except idle) all app ids", "Whitelist user
  app ids", and "Whitelist all app ids".
- powergenius `mNeverOptimizeApps` (5 pkgs, includes `com.termux`),
  `mStandbyUnprotectedApps` (74 pkgs, includes `com.termux`/`.api`/`.boot`),
  `mSmartOptimizeApps` (51 pkgs, `com.termux.api`+`com.termux.boot` only — not
  `com.termux` itself), `mFrequentUsedApps`, `uidAudioInfo`, wakelock
  `termux:service-wakelock`, TermuxService pid 5347 running.

Device/watchdog context at verification time: `mWakefulness=Awake`,
`mDreamingLockscreen=false` (unlocked). Watchdog log shows ssh was failing
~04:37→07:44 (+07, ~3h outage, guard mode, ep=none); recovered 07:44:21
(`adb up via 100.92.65.6:5555`, `ssh fail->ok`, start-all.sh ran), heartbeat
07:48:36 `mode=guard locked=no ssh=ok ep=100.92.65.6:5555`. Because the verdict
is ABSENT the conditional step-2 log watch (`exempt: com.termux in
mExemptPkgList - probe mode`) cannot fire — the exemption was never registered.

## Actions taken (all read-only / board-only)

- No host mutation, no settings changes, no repo commit/push.
- Posted `no-op: read-only Honor exemption verification completed; …` comm with
  full evidence (required zero-commit closeout marker).
- Posted evidence comment on `phone-watchdog-v34-termux-flash-regression` (the
  card holding Tony's answered "verify mExemptPkgList now" request).
- Filed + queued follow-up card `honor-app-launch-exemption-not-reaching-2322db`
  (OPS-2897): investigate where MagicOS 9 persists the App-launch manage-manually
  choice and what trigger populates mExemptPkgList (reboot? force-stop? boot-time
  read?), since the UI toggles verifiably do not land in the CachedFreezer store.

## How to verify

```
ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys powergenius -a"' \
  | tr -d '\r' | grep mExemptPkgList   # com.termux absent; 39 elements
ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys deviceidle"' \
  | tr -d '\r' | grep -n termux       # present in doze whitelist user apps
```

spec_coverage:
  - item: "1. dumpsys powergenius -a via idc03 adb, strip CRLF, extract mExemptPkgList (colon or equals), exact-match com.termux; report PRESENT/ABSENT + list length + relevant line"
    status: done
    note: "ABSENT — 39 elements, no exact or substring match; verbatim line captured above and in card comms"
  - item: "2. If PRESENT: watch phone-watchdog.log ≤300s for 'exempt: com.termux in mExemptPkgList - probe mode'; verify mode=probe heartbeat, ssh TCP/probe, phoneapp :8000/status.json, zero new Termux activity starts"
    status: done
    note: "conditional step — precondition (PRESENT) was false; ABSENT routes to step 3 per spec. Log tail captured anyway: mode=guard ssh=ok after 07:44 recovery"
  - item: "3. If ABSENT: report exact evidence, change nothing; check whether com.termux appears only in doze/battery optimization lists"
    status: done
    note: "evidence above; com.termux found only in deviceidle doze whitelists + powergenius mNeverOptimizeApps/mStandbyUnprotectedApps/mSmartOptimizeApps — never in mExemptPkgList"
  - item: "4. Post comm line beginning exactly 'no-op: read-only Honor exemption verification completed;' with evidence"
    status: done
    note: "posted to card comms at ~07:52 +07 with full evidence"

lessons:
  - "Honor 'App launch → Manage manually' toggles (all 3 ON, Tony-confirmed twice) do NOT populate CachedFreezerManager.mExemptPkgList on this MagicOS 9/Android 15 build — the UI setting and the freezer exemption store are disconnected; do not re-dispatch 'verify the toggle' cards expecting a different result without new evidence."
  - "com.termux being in deviceidle doze whitelists + mNeverOptimizeApps is NOT evidence of the App-launch exemption — grep the exact PGMODULE CachedFreezerManager mExemptPkgList line only."
  - "ssh quoting through `ssh idc03 'python3 - <<PY'` strips inner single quotes — use double quotes inside embedded Python or scp the script."
