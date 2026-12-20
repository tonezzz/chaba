# Dispatch outcome — phone-watchdog-v34-termux-flash-regression (OPS-2874)

Date: 2026-12-20 · Runner: tony-omen · Branch: `dispatch/20261220-205043-regression-follow-up-to-phone-`

## What happened

Tony's 20:35 +07 "Termux issue is back" was **not** a POKE_FG_FLAG
escalation and not an ssh failure — idc03's watchdog log shows ssh=ok
throughout and `locked=no` at every heartbeat (he was actively using the
phone). Phone logcat forensics proved the v3.4 "nonfocus" poke is **not
nonfocus**: every `TermuxFileReceiverActivity` poke makes the com.termux
process itself `am start` `TermuxActivity` ~100ms later
(`TermuxService` `ACTION_SERVICE_EXECUTE` without `EXTRA_BACKGROUND` →
default session action opens the activity; Termux holds
`SYSTEM_ALERT_WINDOW` so the background start succeeds). Result: focus
stranglehold + IME + toast reposts every ~5s while unlocked — exactly
the reported flash. Prior 1Hz `mFocusedApp` probes missed it because the
focus grab self-perpetuates once the Termux task exists.

All remaining invisible-thaw candidates were exhausted live: broadcasts
to non-exported `TermuxOpenReceiver` deliver from shell but cannot run
inside a cgroup-frozen process (cannot self-thaw); both content
providers and `RunCommandService` are permission-walled in
system_server before app delivery; Termux:Widget's invisible path
exists but the package isn't installed and its token is an unreadable
random UUID.

**v3.5 shipped** (PR #392 branch, commit `f60316648e0`, deployed to
idc03 `~/.local/bin/phone-watchdog.sh` sha256 `92de86e2…` at 21:05):
pokes are gated on-device inside the same adb call — skipped only while
`mWakefulness=Awake` AND `mDreamingLockscreen=false` (active unlocked
use, where CachedFreezer can't engage and the TermuxActivity side-effect
is visible). Locked/dozing/asleep poke exactly as v3.4; an ssh-fail
flag bypasses the gate; `--once` passes `force`.

## Live verification (21:05–21:15 +07)

- Awake+unlocked in-use: **zero** receiver/activity STARTs in logcat
  (was ~5s cadence under v3.4) — suppression confirmed.
- Forced sleep test (HOME → KEYCODE_SLEEP): captured
  `cgroup.freeze=1` on uid_10218 sub-cgroups for the first time; pokes
  resumed while Asleep and thawed it — ssh fail→ok in ~50s.
- Second ssh drop at 21:13:40 recovered 21:14:36 via the ssh-fail
  bypass (~56s) — fail-safe path verified end-to-end.
- Post-test: all freeze=0, sshd alive since 19:05, focus on
  UniHomeLauncher (no Termux grab on this wake).
- Immunity test fired mid-sleep-test, aborted cleanly on ssh drop.

## Deliverables

- `scripts/host/idc03/phone-watchdog.sh` v3.5 — commit `f60316648e0` on
  `devin/1797766704-phone-watchdog-nonfocus-unfreeze` (PR #392 branch,
  NOT merged per instructions).
- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v35-inuse-gate.yml`
  — full evidence record (this branch, commit `ee6900282bc`).
- `docs/kb/android-honor-freezer-recovery.md` — v3.4→v3.5 correction +
  live-verify summary.
- Card comms + board request `v3-5-in-use-gate-…-2dac33` asking Tony to
  do the Honor App-launch exemption (still absent from
  `mExemptPkgList` as of 21:00) so the node can move to probe mode.

## How to verify

- idc03: `tail ~/.local/state/phone-watchdog.log` → `v3.5 daemon start
  … inuse_gate=on`, heartbeats `ssh=ok`.
- Phone: `adb -s 100.92.65.6:5555 shell 'dumpsys power | grep
  mWakefulness'` + logcat grep for `TermuxFileReceiverActivity` — no
  STARTs while Awake+unlocked.
- Rollback: `cp ~/.local/bin/phone-watchdog.sh.bak-v34-20261220-210504
  ~/.local/bin/phone-watchdog.sh && systemctl --user restart
  phone-watchdog.service` (v3.2 backup also kept).

## Residual / open

- Overnight soak not yet exercised — first natural full sleep cycle is
  the remaining live test (mechanism already proven by the forced test).
- TermuxActivity may be left frontmost after asleep-pokes; unlock can
  land on Termux once per sleep cycle until the Honor exemption lands.
- `phone-termux-issue-2035-triage` card likely duplicate of this one —
  findings here supersede it.

spec_coverage:
  - item: "1. Inspect live idc03 watchdog log/flags at/after 20:35; determine POKE_FG_FLAG, ssh state, focus/wakefulness/cgroup; match visible event; preserve evidence in card"
    status: done
    note: "Log+flags inspected; no FG escalation, ssh ok throughout, locked=no; logcat forensics identified receiver-poke→TermuxActivity focus stranglehold; evidence in card comms + job yml"
  - item: "2. If Tony says Honor exemption enabled, verify mExemptPkgList / adjust watchdog to probe mode"
    status: partial
    note: "Exemption verified NOT enabled (com.termux absent from mExemptPkgList 20:56+21:00); probe-mode transition pending Tony's UI action — board request raised"
  - item: "3a. Broadcast to non-exported TermuxOpenReceiver with harmless file URI — verify delivery + thaw"
    status: done
    note: "Delivers from shell (result=0) but cannot self-thaw a cgroup-frozen process — dead end, documented"
  - item: "3b. Provider/query or service-permission failure paths — verify actual thaw"
    status: done
    note: "Both providers + RunCommandService permission-walled in system_server before app delivery — cannot reach app, cannot thaw"
  - item: "4. Implement v3.5 in PR #392 branch OR adjust policy to avoid visible disruption while in-use"
    status: done
    note: "No invisible poke exists → in-use gate implemented (f60316648e0), explicit tradeoff in comments/docs"
  - item: "5. Deploy only after live verification; keep v3.2 rollback documented"
    status: done
    note: "Deployed 21:05 after on-device gate verification; backups .bak-v34-20261220-210504 and .bak-v32-20261220-202226 documented in job yml"

lessons:
  - "mFocusedApp sampling at 1Hz misses sub-second focus grabs; the TermuxActivity focus stranglehold self-perpetuates once its task exists — use logcat START u0 events for poke forensics, not focus sampling."
  - "Termux's exported noHistory receivers are NOT nonfocus: TermuxFileReceiverActivity's url-opener path runs TermuxService session-execute without EXTRA_BACKGROUND and opens TermuxActivity — every 'harmless' poke is a focus steal."
  - "CachedFreezer engages within ~60s of KEYCODE_SLEEP on uid_10218 (first live cgroup.freeze=1 capture); sshd freeze is detectable as TCP-open-but-auth-timeout since the kernel completes handshakes on frozen listeners."
  - "Gating pokes on-device inside the same adb shell call (dumpsys power/window decision + exit) is atomic and fail-safe: empty query results leave pokes firing."
