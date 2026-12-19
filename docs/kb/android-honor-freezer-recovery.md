# Honor NAA-LX2 — CachedFreezerManager blackout recovery (2026-12-19)

Card: phone-node-chaba (OPS-2605). Phone: HONOR NAA-LX2, Android 15 / MagicOS 9,
tailnet `chaba-phone` (100.92.65.6), LAN 192.168.2.78 (DHCP, floats).

## Symptom

Phone pings on tailnet/LAN but ALL Termux services blackhole: ssh :8022 banner
timeout, phoneapp :8000 accepts TCP but never responds, telemetry dead. adbd
(wireless debugging :5555 or TLS port) still works — it is a system process,
not subject to the app freezer.

## Root cause (verified 2026-12-19)

Honor PowerGenius (`com.hihonor.powergenie`, module `CachedFreezerManager`)
freezes the entire `com.termux` UID when the screen is off and the keyguard is
locked:

    /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze = 1

All Termux processes (sshd, python services, svc.sh) share that cgroup. The
kernel still completes TCP handshakes on listening sockets, so ports look open
while userspace is frozen — classic "blackhole" signature.

Things that do NOT prevent it (all verified ineffective on MagicOS 9):

- `settings put global cached_apps_freezer disabled` (AOSP flag ignored by PG)
- `device_config put activity_manager use_freezer false` (same)
- deviceidle whitelist (`user,com.termux` present), appops RUN_IN/ANY_IN_BACKGROUND
- Termux:Boot, termux-wake-lock, TermuxService foreground service (fgRunning hours)
- `dumpsys deviceidle disable` — stops doze but NOT the display-sleep freeze

`dumpsys powergenius -a` shows `CachedFreezerManager` module and per-app lists;
com.termux is already in `mStandbyUnprotectedApps` / `mSmartOptimizeApps` —
Honor freezes it anyway when the activity is STOPped behind the keyguard.

## Recovery runbook (no root, no unlock needed for a working window)

1. `adb connect 100.92.65.6:5555` (tcpip survives doze; dies on reboot —
   fallback: wireless-debugging TLS port, discover via `adb mdns services`
   or port scan 30000-50000; idc03 phone-watchdog.sh automates this).
2. Wake + unfreeze (the app stays unfrozen only while the display is awake,
   typically ~1–3 min before re-freeze):

       adb shell 'input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; \
         am start -n com.termux/.app.TermuxActivity'

   Verify: `adb shell cat /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze` -> 0
3. SSH in FAST via idc03 jump — tony-dell's key is NOT authorized on the phone;
   only `~/.ssh/id_ed25519_phone` on idc03 is:

       ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6
       # or from anywhere: ssh -J idc03 ... won't work (idc03 has no agent
       # forwarding need — just run the inner ssh ON idc03)

4. Services self-heal via `~/svc.sh` respawn loops once unfrozen; if a service
   is wedged, `kill -9 <pid>` and svc.sh restarts it in ~30s. `~/start-all.sh`
   is idempotent if a full restart is needed.

## Durable fix (Tony-only, UI)

Honor Settings → Battery → App launch → com.termux → **Manage manually** with
Auto-launch + Secondary launch + Run in background all enabled. PowerGenius
keeps this in its private DB — no adb-writable key was found. A physical
unlock also restores service until the next lock+sleep cycle. Until then the
node lives in freeze/unfreeze cycles covered by idc03's phone-watchdog.timer
(3-min probe → adb wake → start-all.sh).

## Other findings (same session)

- Stale manually-spawned `phoneapp.py` (pid from a leftover debug `bash -c`)
  held :8000 while svc.sh's instance crash-looped on EADDRINUSE (#49). Killed
  the stale pids; svc.sh respawned a clean phoneapp — `/kanban` 200 in ~4ms.
- Deployed `~/phoneapp.py` (382 lines) does NOT contain the `/api/services` +
  `/api/svc_restart` endpoints claimed in card comms 2026-12-19 19:09 — in-app
  service-restart chips were never actually deployed.
- `screen_off_timeout` was raised to 600000 (10 min) during diagnosis; Honor
  still sleeps the display on lock, so it has marginal effect — left in place.
