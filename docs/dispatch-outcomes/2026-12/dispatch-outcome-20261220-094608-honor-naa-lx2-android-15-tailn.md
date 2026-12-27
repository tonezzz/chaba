# Dispatch outcome — phone-node-chaba (OPS-2605), attempt 20261220-094608

Card re-queued 2026-12-20 09:25 after Tony answered the
CachedFreezerManager request ("I will set App-launch manual for Termux on
the phone"). Prior "failure" in the primer was the 2026-12-19 17:38
opencode-lane exit=1 — an executor failure already superseded by the
00:09 and 02:01 dispatches; nothing to re-fix. This run covered the one
live remainder: "node stays reachable as Chaba node".

## What was found

- Phone was frozen again on arrival: tailnet ping OK, :8000 dead, ssh
  banner timeout. Watchdog log on idc03 showed `ssh=fail` continuously
  07:21→09:44 with v3 pokes on cadence — v3's KEYCODE_WAKEUP-only pokes
  hold `mWakefulness=Awake` but do NOT prevent CachedFreezerManager:
  the freezer keys on cached app state and re-froze the com.termux UID
  cgroup ~68s after every recovery.
- adb (uid 2000) is never frozen. Verified thaw/hold: `am start -n
  com.termux/.app.TermuxActivity` (+ KEYCODE_WAKEUP) moved
  `/sys/fs/cgroup/uid_10218/pid_*/cgroup.freeze` 1→0 in ~3s and it stayed
  0 for 5+min under poke-held Awake+locked. All 6 Termux services
  (sshd/phoneapp/board-watch/telemetry/dcim-sync/nest-agent) healthy.

## What changed

- `scripts/host/idc03/phone-watchdog.sh` → v3.1: `poke_daemon` and
  `poke()` now send `input keyevent KEYCODE_WAKEUP; am start -n
  com.termux/.app.TermuxActivity` in the same adb shell call. Deployed
  live on idc03 `~/.local/bin/` + `systemctl --user restart
  phone-watchdog.service` at 09:50:58 +07 (`v3.1 daemon start` in log).
- `docs/kb/android-honor-freezer-recovery.md` — new v3.1 section
  (poke-insufficiency evidence, thaw recipe, freeze-state one-liner,
  App-launch-vs-CachedFreezer subsystem note).
- `docs/ssot/apps/ssot.apps.android-node.yml` — watchdog known_issue
  bullet rewritten for v3.1.
- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v31-foreground-poke.yml`
  — job trail (findings/changes/verification/remaining).
- Commit `d2acc674d53` on dispatch branch (not pushed, per dispatch rules).

## Verified live (idc03, 2026-12-20 ~09:50-09:56 +07)

- `phone-watchdog.service` active, v3.1 daemon start logged.
- Phone: ssh :8022 OK via id_ed25519_phone, `:8000/status.json` 200,
  `:8000/kanban` 200, `cgroup.freeze=0`, heartbeat `mode=guard
  locked=yes ssh=ok`.
- Poke gating unchanged — foregrounding only fires while locked or
  ssh-failing, so no focus-stealing during active phone use.

## Spec coverage

spec_coverage:
  - item: "rename tailscale device"
    status: done
    note: "verified prior dispatch — device now chaba-phone (100.92.65.6)"
  - item: "ssot.apps.android-node.yml catalog"
    status: done
    note: "landed on master via eebe796f; this dispatch updates watchdog bullet to v3.1"
  - item: "Google-OAuth login for Immich"
    status: done
    note: "verified 2026-12-18 (Tony logged in, consent app published)"
  - item: "TP-Link PSK for phone"
    status: done
    note: "closed by OPS-2782/spec-gap dispatch — both TP-Link_C4DC SSIDs saved via adb cmd wifi"
  - item: "node stays reachable as Chaba node (implicit ongoing goal)"
    status: partial
    note: "v3.1 foreground-poke deployed+verified short-horizon (freeze=0, all surfaces 200); long-horizon proof is sustained ssh=ok in watchdog log — 30-min immunity tests still run and will auto-detect Tony's App-launch fix"

## How to verify

- `ssh idc03 'tail ~/.local/state/phone-watchdog.log'` — expect
  `v3.1 daemon start` then sustained `ssh=ok` heartbeats, no new
  ok->fail flapping.
- `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "cat
  /sys/fs/cgroup/uid_10218/pid_*/cgroup.freeze"'` — all 0.
- `curl http://100.92.65.6:8000/status.json` from a tailnet host — 200.

lessons:
  - KEYCODE_WAKEUP pokes hold the screen awake but do NOT stop Honor
    CachedFreezerManager — it freezes on cached-app state; only
    foregrounding the app (`am start com.termux/.app.TermuxActivity`)
    thaws/holds cgroup.freeze=0.
  - adb shell (uid 2000) is never in the frozen Termux cgroup — full
    recovery possible while ssh/phoneapp are blackholed.
  - Tony's "App-launch manual" (HwStartupManager) and CachedFreezerManager
    (PowerGenius) are different Honor subsystems — don't assume one fix
    covers the other; verify via cgroup.freeze, not settings UI.
