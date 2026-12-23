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

## Update 2026-12-20 — poke-hold recovery + why single wakes fail

Two new verified findings changed the recovery math:

- **Effective screen timeout is ~10 s, not 600 s.** While the secure
  keyguard is up, WindowManager applies
  `mUserActivityTimeoutOverrideFromWindowManager=10000` — dumpsys power
  shows `Screen off timeout: 10000 ms` even though
  `screen_off_timeout=600000`. KEYCODE_WAKEUP alone therefore buys only a
  ~10 s awake window before the display re-sleeps and the UID cgroup
  re-freezes (`mLastSleepReason=timeout`). `stay_on_while_plugged_in=15`
  is set but useless — phone is not charging (`mPlugType=0`).
- **Doze is NOT frozen.** The freezer only engages at
  `mWakefulness=Asleep`. Sustained KEYCODE_WAKEUP pokes (~every 5 s, under
  the 10 s override) hold the phone in `Dozing`/awake with
  `cgroup.freeze=0` indefinitely — screen stays effectively dark in Doze,
  battery cost is modest. Verified live: 60 s poke loop → Dozing,
  freeze=0, `:8000` 200, ssh pubkey accepted from idc03.

`~/.local/bin/phone-watchdog.sh` on idc03 was upgraded (backup
`phone-watchdog.sh.bak-20261220`) to a poke-hold loop: after adb connect
it fires KEYCODE_WAKEUP every ~5 s for up to `PHONE_WATCHDOG_HOLD`
(default 300 s) while a background prober watches ssh; on recovery it
runs `start-all.sh`, then linger-pokes `PHONE_WATCHDOG_LINGER`
(default 120 s) before exiting — the linger covers the 3-min timer gap
since refreeze takes ~1-3 min once pokes stop. Verified end-to-end
2026-12-20 01:53 —
recovered ssh from a frozen state in ~2 min wall (mostly adb endpoint
discovery). Observed duty with the linger is ~50%: ~2.5-3 min unfrozen
per ~5.5 min cycle — the durable fix below remains Tony's App-launch
setting.

Also verified 2026-12-20: `adb shell cmd wifi add-network|connect-network|
list-networks` works on this build (Android 15) **even while the Termux
UID is frozen** — shell uid is not in the frozen cgroup. Used it to save
`TP-Link_C4DC` + `TP-Link_C4DC_5G` onto the phone (PSK from
`~/.config/secrets/tp-link-wifi.env` on tony-omen — see
ssot.apps.android-node.yml). Phone stayed on TONY-WIFI_2.4G-ext
(RSSI -48 vs TP-Link_C4DC -60) — TP-Link is now failover, not primary.

## Update 2026-12-20 (later) — watchdog v3 daemon

`phone-watchdog` on idc03 was upgraded from oneshot+timer bursts to a
persistent daemon (`Type=simple`, `Restart=always`; timer kept as backstop).
Canonical source now lives in the repo: `scripts/host/idc03/phone-watchdog.sh`
(+ `.service`/`.timer` beside it) — previously the script existed only on
idc03. Three modes:

- **guard** — a dedicated `poke_daemon` background loop fires
  `KEYCODE_WAKEUP` every ~5s (flag-file gated), holding the phone out of
  `Asleep` so the UID cgroup never freezes. Pokes pause while the keyguard
  is *unlocked* (unlocked+asleep does not freeze, and poking then would
  hold the screen on) and resume instantly if ssh fails.
- **test** — every 30min pokes pause 120s; if ssh survives an observed
  Asleep+locked window the freezer is considered fixed → probe mode.
- **probe** — no pokes, ssh check every 20s; any failure drops back to
  guard. Self-corrects if the fix is reverted.

Why the dedicated poke loop: idc03 runs at load ~20 on 4 cores — main-loop
process-spawn stalls were stretching poke-to-poke past the 10s keyguard
override, letting the phone sleep+freeze ~35% of the time even with
"continuous" pokes in the main loop. Isolating pokes to a loop that does
one adb call + one file check per ~5s fixed it (verified: freeze=0
sustained, no poke gaps >9s logged).

ssh probes are async (background subshell → result file) so a hung ssh can
never stall pokes. `phone-watchdog.sh --once` remains for manual recovery.

## Update 2026-12-20 (v3.1) — pokes must also foreground Termux

v3's KEYCODE_WAKEUP-only pokes did **not** actually prevent re-freeze:
watchdog log showed `ssh=fail` continuously 07:21→09:44 with pokes on
cadence, flapping ok→fail ~68 s after every recovery. The freezer keys on
*cached app state*, not just display sleep — a backgrounded com.termux
re-freezes even while pokes hold `mWakefulness=Awake`.

Verified fix (idc03 adb, 2026-12-20 ~09:47 +07): foregrounding the app
unfreezes instantly and holds:

    adb shell 'input keyevent KEYCODE_WAKEUP; \
      am start -n com.termux/.app.TermuxActivity'
    # or: monkey -p com.termux -c android.intent.category.LAUNCHER 1

`pid_5347/cgroup.freeze` went 1→0 in ~3 s and stayed 0 for 5+ min under
poke-held Awake+locked (`mFocusedApp=com.termux/.app.TermuxActivity`).

v3.1 change: `poke_daemon` and `poke()` now send
`input keyevent KEYCODE_WAKEUP; am start -n com.termux/.app.TermuxActivity`
in the same adb shell call (~free). Pokes only run while locked or while
ssh is failing, so Tony never sees Termux steal focus during active use.
Watch for `v3.1 daemon start` in `~/.local/state/phone-watchdog.log` on
idc03 and sustained `ssh=ok` heartbeats as the verification signal; the
30-min immunity test still auto-detects if Tony's App-launch fix lands.

Freeze-state check without ssh:

    adb shell 'for f in /sys/fs/cgroup/uid_10218/*/cgroup.freeze; \
      do echo "$f=$(cat $f)"; done'

Note: Tony's "App-launch → Manage manually" setting (answered 2026-12-20
08:37) lives in Honor's HwStartupManager — a different subsystem from
CachedFreezerManager. It may reduce process kills but is NOT verified to
exempt the UID cgroup from freezing; treat v3.1 foreground-pokes as the
load-bearing mitigation until the immunity test proves otherwise.

## Update 2026-12-20 (v3.2) — poke coverage gaps during outages

Postmortem of the 10:24→ outage (phone dark ~30 min, adb unreachable):
two watchdog gaps let the freeze deepen while the guard was "running".

1. **Pokes stopped during EP="" dead windows.** `poke_daemon` only fired
   when the main loop's live `EP` was set; whenever `adb_ok` failed the
   flag file was removed and pokes stopped until the next successful
   `discover()` (~15–65 s later). Each gap let the phone reach Asleep and
   re-freeze. v3.2: the flag now gates on `$EPFILE` (last known endpoint,
   persists across dead windows) and `poke_daemon` runs `adb connect`
   itself before each poke — transport re-establishment no longer waits
   on the main loop.
2. **Immunity test fired mid-outage.** The 30-min test paused pokes for
   120 s even while `ssh=fail` — a guaranteed freeze on top of an active
   one (observed 10:51). v3.2: tests only start when `LAST_SSH=ok`;
   otherwise `NEXT_TEST` is deferred by `TEST_EVERY`.

Trade-off accepted: pokes can now fire on a stale `LOCKED` flag during
EP="" windows, so `am start` may briefly foreground Termux on an
unlocked in-use phone — requires EP="" AND ssh=fail simultaneously,
i.e. the node is already degraded. The poke command itself is unchanged
(v3.1-verified thaw path).

Deployed 2026-12-20 10:53 +07 (`v3.2 daemon start` in the log). Phone
was still dark at deploy time — v3.2's value is proven on the NEXT
outage, not this one. If the phone stays dark for hours, suspect
physical state (powered off / out of WiFi coverage / Tony's App-launch
change force-stopped com.termux — in that case sshd is dead, not frozen,
and only opening the Termux app or rebooting revives it; the watchdog
cannot restart Termux services over adb).

## Update 2026-12-20 (v3.4→v3.5) — the "nonfocus" receiver poke is NOT nonfocus

v3.4 replaced routine `TermuxActivity` pokes with a SEND intent to the
exported noHistory `TermuxFileReceiverActivity` (URL text + no-op
`~/bin/termux-url-opener`), verified to thaw `cgroup.freeze` in ~1-6s.
Deployed 20:22; Tony reported "Termux issue is back" at 20:35.

Logcat forensics proved the poke is **not** nonfocus: the receiver's
`handleUrlAndFinish` runs `termux-url-opener` through TermuxService
`ACTION_SERVICE_EXECUTE` **without `EXTRA_BACKGROUND`**, so the service
defaults to `OPEN_ACTIVITY` and the com.termux process itself starts
`TermuxActivity` (`LAUNCH_SINGLE_TASK`, uid 10218) ~100ms after every
poke. Termux holds `SYSTEM_ALERT_WINDOW`, so the background start
succeeds: TermuxActivity RESUMEs, takes window focus, schedules the IME,
and reposts its notification — every ~5s while the phone is unlocked+in
use. `mFocusedApp` sampling at 1Hz missed it in earlier probes because
the focus stranglehold self-perpetuates once the Termux task exists.

Every adb-reachable invisible thaw was re-exhausted and is dead:
broadcasts to the non-exported `TermuxOpenReceiver` deliver from shell
(`file:///nonexistent` early-returns, zero UI) but cannot run inside a
cgroup-frozen process, so they cannot self-thaw; both content providers
and `RunCommandService` are permission-walled in system_server before
app delivery; Termux:Widget's `TermuxLaunchShortcutActivity` is the only
genuinely invisible path (`APP_SHELL` runner → `EXTRA_BACKGROUND=true`)
but the package is not installed and its execution token is a random
UUID in unreadable shared_prefs.

**v3.5 fix (PR #392, commit f60316648e0, deployed 21:05):** pokes are
gated on-device inside the same adb shell call — skipped only while
`mWakefulness=Awake` AND `mDreamingLockscreen=false` (active unlocked
use, where CachedFreezer cannot engage). Locked/dozing/asleep poke
exactly as v3.4, invisibly. An ssh-fail flag bypasses the gate.

Live-verified 21:05-21:15 same evening: zero receiver/activity STARTs
while Tony used the phone unlocked; a forced sleep test captured
`cgroup.freeze=1` on uid_10218 for the first time, pokes resumed while
Asleep and thawed it (ssh fail->ok in ~50s); a second ssh drop while
the phone settled recovered in ~56s via the ssh-fail bypass. Residual:
TermuxActivity may be left frontmost after pokes run while asleep — on
unlock the user can land on Termux once per sleep cycle until the Honor
exemption below lands and the node moves to probe mode.

## Update 2026-12-21 (v3.8) — launcher reset after receiver pokes

The remaining v3.5/v3.7 residual was task ordering, not a renewed freeze:
FileReceiver pokes kept ssh/phoneapp alive but left `TermuxActivity`
frontmost behind the secure keyguard, so unlocking could land on Termux
once per sleep cycle.

Verified negative/positive reset evidence:

- `KEYCODE_HOME` does not reorder tasks behind the secure keyguard.
- The exported foreground broadcast path is permission-denied or hits the
  wrong process/cgroup.
- A generic launcher HOME intent **does** reorder tasks behind the secure
  keyguard without dismissing it:

      am start -f 0x10000000 -a android.intent.action.MAIN \
        -c android.intent.category.HOME

- Stress test OPS-2917 ran 44 cycles of exact v3.7 FileReceiver thaw +
  ~2s delay + generic HOME reset at ~4.8s cadence behind the keyguard.
  Launcher focus dominated, `mDreamingLockscreen=true` stayed engaged,
  uid_10218 and node-critical pid_5347 remained `cgroup.freeze=0` in all
  79 samples, ssh passed 16/16, and phoneapp returned 200 sixteen times.

v3.8 therefore appends the launcher reset to routine receiver pokes,
except when the phone is actively Awake+unlocked. It also treats
`POKE_SLEEP` as total cadence rather than extra idle time because the
reset intentionally adds about two seconds inside the adb shell call.

## Update 2026-12-21 (v3.9) — Termux:Widget invisible thaw production path

OPS-2919 proved the official signature-matched Termux:Widget
`TermuxLaunchShortcutActivity` is the first genuinely invisible thaw path:
`Theme.NoDisplay`, `noHistory`, background runner, no focus/task artifact.
Over 180s behind the secure keyguard it kept the node-critical cgroup
unfrozen, ssh 33/33, phoneapp 32/32, and never held focus.

Production v3.9 prefers a shortcut named
`~/.shortcuts/tasks/watchdog-thaw` through that widget activity. The
execution token is a device-local UUID. Do **not** pass it inline in adb
shell commands: raw adbd logcat records command lines. The provisioning
helper is `scripts/host/idc03/phone-watchdog-widget-token-bootstrap.sh`;
it writes the token only on the phone as chmod-600
`/data/local/tmp/.config/secrets/phone-watchdog-widget.env` and adb-pushes
a separate chmod-600 helper to `/data/local/tmp/chaba-termux-widget-thaw`.
The helper contains no inline token, reads the env file at runtime, and no
host-side backup is kept. Runtime executes only:

    sh /data/local/tmp/chaba-termux-widget-thaw

so the token is not exposed in watchdog logs or adb command lines. The
shortcut writes a unique execution stamp under
`/sdcard/Android/media/com.termux`; live Honor/Android 15 evidence showed
Termux's app-specific external-files directory was not writable even to
the app uid, while the Android/media path was writable by Termux and
readable by shell. If the token is stale, the shortcut is missing,
or the helper cannot verify execution, it exits nonzero and v3.9
automatically falls back to the v3.8 FileReceiver+launcher-reset path.
`PHONE_WATCHDOG_WIDGET=off` plus a service restart is the non-destructive
runtime rollback; sustained ssh failure still escalates to
`TermuxActivity` regardless.

Production verification passed during a natural lock window on 2026-12-21
21:42:35-21:55:31 +07: 48/48 samples kept the keyguard engaged, focus on
NotificationShade, ssh and phoneapp healthy, and uid_10218 unfrozen; 14
samples were Asleep, the widget stamp was never older than 8s, and neither
Termux nor Termux:Widget took focus. Earlier same-evening transport loss
coincided with the phone being on the external `TONY-IP` network rather
than home wifi and is not attributed to the widget thaw path.

## Update 2026-12-23 — reboot survival: TLS adb is the durable endpoint

Card `chaba-phone-adb-tcpip-persistence`; full decision doc
`docs/ssot/jobs/infrastructure/2026-12-23-phone-adb-tcpip-persistence-decision.yml`.

Verified on-device + via a deliberate `adb reboot` (~09:11 +07):

- `adb tcpip 5555` does **not** survive reboot and cannot be made to:
  `service.adb.tcp.port`/`persist.adb.tcp.port` are empty post-boot,
  `ro.adb.secure=1` (no `adb root`), and adb shell cannot write
  `persist.*` props. Retired as a recovery step.
- **Wireless debugging (TLS) is the only adb transport that returns by
  itself** — but it is *unlock-gated*: ~15 min post-reboot with the
  phone on wifi, no TLS port answered in 30000-50000 on LAN or
  tailnet, and Tailscale/sshd/:8000 were all equally dark (FBE
  first-unlock gate). After the one mandatory unlock, adbd TLS,
  Tailscale, Termux boot chain, and the native app all self-start.
- MagicOS needs **no `adb pair` step**: the existing adbkey on idc03 is
  accepted (`adb devices` shows `device`, not `unauthorized`). The TLS
  port is ephemeral per boot (seen 35179, 35189, 38321) — discovery is
  mDNS `_adb-tls-connect` + throttled 30000-50000 scan, already
  automated in phone-watchdog v3.11 (`~/.local/bin/phone-watchdog.sh`,
  EPFILE-cached).
- Per-reboot runbook is therefore: **unlock the phone once** →
  everything else self-heals hands-off. If a post-unlock check ever
  shows `adb_wifi_enabled` got reset by the reboot, re-toggle
  Developer options → Wireless debugging once (~10 s, no PC needed).

## Durable fix (Tony-only, UI)

Honor Settings → Battery → App launch → com.termux → **Manage manually** with
Auto-launch + Secondary launch + Run in background all enabled. PowerGenius
keeps this in its private DB — no adb-writable key was found. A physical
unlock also restores service until the next lock+sleep cycle. Until then the
node lives in freeze/unfreeze cycles covered by idc03's phone-watchdog.timer
(3-min probe → adb poke-hold → start-all.sh).

## Other findings (same session)

- Stale manually-spawned `phoneapp.py` (pid from a leftover debug `bash -c`)
  held :8000 while svc.sh's instance crash-looped on EADDRINUSE (#49). Killed
  the stale pids; svc.sh respawned a clean phoneapp — `/kanban` 200 in ~4ms.
- Deployed `~/phoneapp.py` (382 lines) does NOT contain the `/api/services` +
  `/api/svc_restart` endpoints claimed in card comms 2026-12-19 19:09 — in-app
  service-restart chips were never actually deployed.
- `screen_off_timeout` was raised to 600000 (10 min) during diagnosis; Honor
  still sleeps the display on lock, so it has marginal effect — left in place.

## Update 2026-12-23 — dead-Termux layer: native revive verb (OPS-3119)

New failure mode covered: phone rebooted ~23:00 locked → FBE withheld
BOOT_COMPLETED → unlock ~06:00 did NOT restore the stack this time
(Termux:Boot post-FBE delivery is best-effort — see
`docs/ssot/jobs/infrastructure/2026-12-22-chaba-phone-termux-boot-fbe-unlock-gate.yml`
and `2026-12-23-chaba-phone-hands-off-revival.yml`). adb was blind too
(`ep=none` — wireless debugging does not survive reboot; `adb tcpip 5555`
never persists). The Chaba App native agent (v0.4.0+, separate uid, own
FGS) stayed alive — that is the whole point of the takeover design.

chaba-phone commit `e7de017` adds:

- `phone-cmd: revive` (aliases `termux_up`, `termux`) on the OPS-0061
  card: fires launch intents at com.termux in order — launcher intent,
  explicit `.app.TermuxActivity`, Termux:Widget
  `TermuxLaunchShortcutActivity` (best-effort; real shortcuts need the
  device-local token), `TermuxService` probe — then polls :8000/:8022
  for 55s and reports back on the card.
- AUTO-REVIVE: takeover engages only when BOTH ports REFUSE (a freeze
  still completes TCP handshakes, so it cannot misfire). Dead stack
  >3min → one revive attempt, then max once per 30min, each logged to
  card comms.
- Manifest: `SYSTEM_ALERT_WINDOW` (required — Android 10+ silently
  drops background activity starts without the "Display over other
  apps" app-op; grant once in Settings > Apps > Chaba App) and
  `<queries>` for com.termux/com.termux.widget.

Caveat: revive launches TermuxActivity, whose interactive session runs
~/.bashrc — whether that rc chains to ~/start-all.sh is UNVERIFIED
(phone offline during implementation). If ports stay dead after revive,
run `bash ~/start-all.sh` once in Termux, then add the hook:
`grep -q start-all ~/.bashrc || echo '~/start-all.sh &' >> ~/.bashrc`.

## Update 2026-12-23 (later) — revive verb + wireless-debugging persistence VERIFIED LIVE (OPS-3121)

Full trail: `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-hands-off-revival-verify.yml`.

- **~/.bashrc hook EXISTS** (verified on-device): line 5 is
  `( flock -n 9 || exit 0; bash ~/start-all.sh ) 9>>~/start-all.lock >>~/start-all.log 2>&1 &`
  — every Termux session self-heals the stack; no manual step needed.
- **Wireless debugging PERSISTS across reboot on MagicOS 9**: adbd TLS
  returned post-reboot on a new ephemeral port (39493 vs 35179) with NO
  re-pairing — pairing keys survive while the Developer-options toggle
  stays on. Port randomizes per boot (discover via `adb mdns services`
  or 30000-50000 scan; idc03 phone-watchdog automates this).
- **Native revive verified end-to-end**: `phone-cmd: revive` on
  honor-phone-devnest-edge-eval → uid-10260 TermuxActivity+widget
  launches → bashrc → start-all.sh → sshd:8022 + all 5 svc.sh +
  phoneapp:8000 <60s after `am force-stop com.termux`.
- **SYSTEM_ALERT_WINDOW is LOAD-BEARING**: it was default-denied;
  granted via `adb shell appops set dev.chaba.phone.debug
  SYSTEM_ALERT_WINDOW allow`. Without it background revive launches
  are silently dropped (BAL). Check `appops get` after any reinstall —
  appops survive updates but a fresh install resets to default.
- **Stale-APK hazard**: a v0.7.0 build installed 09:41 predated the
  e7de017 merge — phone ran "0.7.0" WITHOUT the revive verb for ~20min.
  Version string ≠ feature content; verify behavior, not versionName.
- **App-update kills the agent**: `adb install -r` stops ChabaService
  and START_STICKY does not revive it while locked/cached (pending
  start sat callStart=false >5min). Remote recovery:
  `am start -n dev.chaba.phone.debug/dev.chaba.phone.MainActivity`
  then `run-as dev.chaba.phone.debug am startservice --user 0 -n
  dev.chaba.phone.debug/dev.chaba.phone.ChabaService`.
- **Watchdog v3.12 app-heartbeat suppression cannot engage during an
  outage**: every failed ssh probe refreshes APP_POKE_HOLD_UNTIL=+1800s,
  so with adb up the watchdog always wins the revive race — native
  revive's unique coverage remains the ep=none (adb dead) case.

Hard floor unchanged: FBE first-unlock-after-every-reboot is mandatory;
no remote path exists. Everything after first unlock is now automated
on two independent layers (watchdog adb poke + native revive).
