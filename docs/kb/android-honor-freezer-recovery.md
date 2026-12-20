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

## Update 2026-12-20 (v3.3 candidate) — non-UI sticky unfreeze, foreground only as escalation

Tony reported the visible failure mode created by v3.1/v3.2: while he uses
another app, Termux becomes cached, ssh flaps down, the watchdog detects the
failure, and `am start` pulls Termux back over the foreground app. The
watchdog was working as designed for node reachability, but the thaw path
itself caused the user-visible loop.

AOSP Android 14+ exposes a non-UI freezer control:

    adb shell 'am unfreeze --sticky com.termux'

In current AOSP source this sets `ProcessCachedOptimizerRecord.freezeSticky`;
`CachedAppOptimizer.freezeAppAsyncLSP` then skips non-forced automatic freezes
for that process for the process lifetime. v3.3 therefore layers mitigation:

1. In guard mode, continuously apply `am unfreeze --sticky com.termux` plus a
   no-action `am startservice -n com.termux/.app.TermuxService` lifecycle poke.
   Both are UI-invisible, so this also runs while the phone is unlocked/in use.
2. Keep `input keyevent KEYCODE_WAKEUP` in the locked-screen/ssh-failure poke
   path as before.
3. Use `am start -n com.termux/.app.TermuxActivity` only after ssh has stayed
   down for `FG_AFTER` seconds (default 120). It is now an outage escalation,
   not the routine thaw mechanism.
4. Before each 30-min immunity test, remove the poke flags, wait out one
   in-flight adb connect+shell call, then clear the stickiness once with
   plain `am unfreeze com.termux`. Otherwise either the sticky exemption
   itself or a just-started poke can survive into the test and measure v3.3
   rather than native immunity.

Live result (OPS-2866, 2026-12-20 19:33-19:45 +07): **negative on Honor**.
MagicOS accepted `am unfreeze --sticky com.termux`, but PowerGenius still
re-froze the process within seconds; even a 5s sticky/service poke cadence
left `cgroup.freeze=1` for ~45s+. RunCommandService, both ContentProviders,
direct cgroup writes, and broadcast entry points were all permission-walled
or absent. v3.3 was therefore never deployed.

`--once` manual recovery still foregrounds Termux once by default because an
operator-invoked recovery prioritizes certainty; set
`PHONE_WATCHDOG_ONCE_FOREGROUND=0` to avoid that.

## Update 2026-12-20 (v3.4) — FileReceiver SEND poke, later disproven as non-focus

OPS-2868 initially appeared to find a working non-focus lifecycle poke on the
installed Termux 0.118.3 build, but the v3.4 regression below shows that this
was an incomplete conclusion. The exported noHistory receiver is
`com.termux/.filepicker.TermuxFileReceiverActivity` (the
`.app.api.file.FileShareReceiverActivity` name exists only on newer upstream
master). Required phone-side prep is a no-op URL opener:

    mkdir -p ~/bin
    cat > ~/bin/termux-url-opener <<'EOF'
    #!/data/data/com.termux/files/usr/bin/sh
    exit 0
    EOF
    chmod 700 ~/bin/termux-url-opener

Watchdog v3.4 provisions that file only when absent; it never overwrites a
user-configured opener. The verified thaw command is:

    adb shell 'am start -f 0x00010000 -a android.intent.action.SEND       -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/"       -n com.termux/.filepicker.TermuxFileReceiverActivity'

`0x00010000` is `FLAG_ACTIVITY_NO_ANIMATION`. Live evidence: cold-frozen
`cgroup.freeze` went 1→0 in ~6s, warm/in-use thaw took ~1s, and while Tony
was actively using the Devin app `mFocusedApp` never left
`ai.cognition.devin/.MainActivity` in any sample. A 3min hold test at ~5s
cadence kept ssh up; PowerGenius re-froze within ~5-10s after pokes stopped,
so the existing 5s poke cadence is required.

v3.4 regression (Tony report 2026-12-20 20:35, root-caused by OPS-2874):
the receiver itself is only no-history, not focus-safe. Every poke makes
`com.termux` execute the URL through `TermuxService`; because the service
session-execute path lacks `EXTRA_BACKGROUND` and Termux holds
`SYSTEM_ALERT_WINDOW`, Termux then starts `TermuxActivity` itself. In normal
use that stole focus about every 5s. The original in-use `mFocusedApp` samples
missed this mechanism even though they showed no persistent external focus
change. v3.4 therefore must not be described or reused as a routine non-focus
poke while the phone is awake and unlocked.

Caveats retained: each `am start` is user activity and keeps the device awake
while pokes are active (same trade-off as v3.2). TermuxService already runs
as a foreground service with a partial wake lock, and PowerGenius freezes it
anyway — wake-lock/FGS changes are not a fix.

## Update 2026-12-20 (v3.5) — in-use gate, deployed mitigation

v3.5 keeps the FileReceiver thaw mechanism only where it is effectively
invisible, and adds an in-use gate:

    mWakefulness=Awake AND mDreamingLockscreen=false -> skip the poke sequence

The gate is bypassed when ssh is already failing, because reachability is
already degraded and recovery takes precedence. `--once` remains forceful
manual recovery. TermuxActivity foregrounding is still the final escalation
after sustained ssh failure.

Deployment/evidence: v3.5 was deployed on idc03 at ~21:05 +07 (PR #392 head
`f60316648e0`, live script sha256 prefix `92de86e2`). From 21:05-21:09 while
Tony used the unlocked phone, logcat showed zero starts of either
`TermuxFileReceiverActivity` or `TermuxActivity`; under v3.4 the same path
was firing about 13 times per 95s. This confirms the user-visible flashing
loop is fixed for active use.

Residual limitation: pokes still run while asleep/locked because that is the
only verified thaw mechanism. They can leave `TermuxActivity` frontmost, so
unlocking after a sleep/lock cycle may land on Termux once. This is much less
harmful than continuous focus stealing but is not the desired final state.
The Honor manual app-launch exemption remains the durable fix; Termux:Widget
is a possible future invisible execution path but was not installed/provisioned
in this iteration.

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
