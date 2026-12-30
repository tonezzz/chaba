# Dispatch outcome — chaba-phone-find-a-non-foreground-keepal-8426bb

## What was found

The card's investigation was already executed across sibling cards
(12-20 → 12-22); this dispatch consolidated the verdict, verified the
deployed state live, and recorded the decision.

- **Done-when (a) is satisfied in production.** The verified non-UI
  thaw path is the Termux:Widget NoDisplay shortcut
  (`~/.shortcuts/tasks/watchdog-thaw`, signature-verified F-Droid add-on,
  shared uid 10218). Verified invisible live: OPS-2919 34/34 pokes with
  zero node impact; v3.9 natural-lock verify 48/48 clean samples,
  keyguard preserved. Deployed as `routine_thaw=widget-helper` since
  v3.9 and still primary in **v3.10 running on idc03 right now**
  (daemon start 2026-12-23 08:59:12 +07), with the v3.8
  FileReceiver+launcher-reset path as automatic fallback and
  TermuxActivity reserved for sustained ssh failure.
- **Path 1 (app-launch-manual) disproven as the freezer fix.** The
  setting persists and reaches powergenie `mNeverOptimizeApps` /
  `isFrzWhitelistByUser`, but `CachedFreezerManager.mExemptPkgList` —
  the store it was hoped to populate — is Honor/cloud-curated and feeds
  the *disabled* Google CachedAppOptimizer
  (`use_freezer=false`, `cached_apps_freezer=disabled`). The real
  freezer is Honor `HnFreezerController` via powergenie hibernation.
  The setting stays ON as a complementary never-optimize signal; it is
  not what keeps Termux alive — the widget poke is.
- **Path 2 exhausted then solved:** every non-UI com.termux component
  is permission-walled for adb shell; `com.termux.api` is a separate
  pid-cgroup and cannot thaw the main process. Only the widget
  shortcut thaws without focus steal.
- **Path 3** lives on as the native chaba-phone app (separate uid, own
  FGS, board-api heartbeat) under honor-phone-native-app /
  chaba-app-v0-2 — not needed for keepalive while widget thaw holds.
- **Path 4 (accept v3.2 focus-steal) not needed** — widget thaw is
  strictly better.

## Live state at close (2026-12-23 ~09:05 +07)

- Phone had been dark ~10h: reboot ~22:55 while locked → FBE withheld
  BOOT_COMPLETED → no Termux (same signature as the 12-22 incident).
  First unlock this morning restored the boot chain; watchdog logged
  `ssh fail->ok` 08:59:41 + `phoneapp consumer proof ok` 08:59:54.
- Verified on-device via ssh:8022: uptime ~10h, `sys.boot_completed=1`,
  sshd + start-all.sh supervisors up, widget helper present at
  `/data/local/tmp/chaba-termux-widget-thaw`.
- **New gap found + carded:** `persist.adb.tcp.port`/`service.adb.tcp.port`
  are empty — adb :5555 does not survive reboot, so during the outage
  the watchdog ran `ep=none` and the widget thaw could not fire at all.
  Filed `chaba-phone-adb-tcpip-persistence` (OPS-3120, queued) for a
  durable remote adb path (USB one-shot, wireless-debugging TLS, or
  documented manual acceptance).

## Deliverables

- Decision record: `docs/ssot/jobs/infrastructure/2026-12-23-phone-nonforeground-keepalive-decision.yml` (committed ce509db3a3f)
- Follow-up card: `chaba-phone-adb-tcpip-persistence` (OPS-3120, queued)
- Residual locked-window soak already tracked: `phone-watchdog-v39-locked-window-remainder` (backlog)

## How to verify

- `systemctl --user status phone-watchdog.service` on idc03 → v3.10,
  `routine_thaw=widget-helper` in the daemon-start log line.
- On phone: `ssh -p 8022 tony@100.92.65.6 'ls /data/local/tmp/chaba-termux-widget-thaw'`.
- Decision doc verdict_per_path maps each spec bullet to evidence.

spec_coverage:
  - item: "1. TONY-ONLY UI — verify App launch > Manage manually prevents PowerGenius CachedFreezer"
    status: done
    note: "Investigated to ground truth (OPS-2897 job doc): setting persists to mNeverOptimizeApps/isFrzWhitelistByUser but mExemptPkgList is a dead end feeding the disabled Google freezer; real freezer is HnFreezerController. Moot — widget thaw is the deployed fix."
  - item: "2. Enumerate exported com.termux components for a non-UI poke target"
    status: done
    note: "Exhausted (all permission-walled); Termux:Widget add-on provided the working invisible poke — verified OPS-2919, deployed v3.9+."
  - item: "3. Alternative keepalive topologies off the com.termux cgroup"
    status: partial
    note: "com.termux.api ruled out (separate cgroup); native chaba-phone app (separate uid FGS + heartbeat) is the live version, tracked under honor-phone-native-app/chaba-app-v0-2. Not required for done-when."
  - item: "4. If none work: accept/tune v3.2 foreground-poke loop"
    status: done
    note: "Not needed — a strictly-better non-UI path (widget thaw) exists and is deployed; documented in decision record."
  - item: "Done when: (a) verified non-UI thaw wired into phone-watchdog / (b) app-launch-manual verified / (c) documented decision accepting v3.2"
    status: done
    note: "(a) satisfied: routine_thaw=widget-helper live in v3.10 on idc03 with v3.8 fallback; decision doc records (b) disproven and (c) unnecessary."

lessons:
  - "adb tcpip :5555 does NOT survive reboot on chaba-phone (no persist.adb.tcp.port) — after any reboot the watchdog runs ep=none and ALL adb-mediated recovery (incl. widget thaw) is dead until physical USB/`adb tcpip` or unlock-side recovery; OPS-3120 tracks the durable fix."
  - "Phone dark ~10h signature this time was locked-reboot/FBE (tailscale pong + zero Termux TCP), NOT freezer and NOT battery — uptime on recovery (~10h) dates the boot; check `sys.boot_completed` + uptime before assuming freezer."
  - "v3.10 daemon restart at 08:59:12 coincided with ssh fail->ok at 08:59:41 — the restart did NOT cause recovery (no adb endpoint); it was the physical unlock delivering BOOT_COMPLETED. Don't credit watchdog restarts with phone recoveries when ep=none."
  - "Honor 'App launch > Manage manually' writes the appstart/HSM store -> powergenie mNeverOptimizeApps, NOT CachedFreezerManager.mExemptPkgList (Honor-cloud pg_config_list.xml, dead end feeding the disabled Google freezer)."
