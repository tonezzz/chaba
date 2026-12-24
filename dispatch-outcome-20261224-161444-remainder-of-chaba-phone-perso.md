# dispatch-outcome — chaba-phone-persona-icon-menu-spec-gap-spec-gap

REMAINDER (gen=2) of chaba-phone-persona-icon-menu — uncovered item:
**on-device verification of the row/lock/switch behavior**. Target
device: chaba-phone (HONOR NAA-LX2) via omen adb
(192.168.2.79:41165).

## Status: BLOCKED on device lock — partial remote verification done

The phone is **locked** (deviceLocked=1, trustState=UNTRUSTED,
face+PIN; 3 fingerprints enrolled). No adb path exists to unlock or
inject BiometricPrompt (`cmd fingerprint` = help+sync only,
`locksettings` needs --old credential, `wm dismiss-keyguard` refused).
UI verification cannot proceed until someone unlocks the phone.
needs-input.txt filed asking for unlock / the 30s human claim step.

## What was verified remotely this run

- **Shipping build identified**: phone runs 0.9.65+0b3f671 vc65
  (installed today 15:02 +07) — the v2 dispatch branch, NOT the vc17
  local verify build from the 2026-12-23 pass. The persona code was
  re-verified at that commit (trail doc below).
- **claimFor/switch paths re-verified in shipping source**: ungated
  apply when service/voice down; gated claim (fingerprint→voice match)
  when live; `PersonaBus.apply`→`ChabaService.setPersona`→
  `VoiceSession.switchPersona` reconnects WS on the new lane's
  endpoint+key. PersonaChatScreen confirmed view-only (no lane
  connection of its own — no gate bypass).
- **Backend forensics (idc03)**: today the phone touched ONLY
  ada-ha-ada :8006 (matching pref persona=ada_dev): voice /ws session
  c83fe1a0c0 16:08 +07 (15s), ws-control connects 16:24–16:27 +07.
  Zero sessions on ada-kk/ada-ha-tony — consistent with no switch.
- **Guest lane still dark**: no ADA_API_KEY_GUEST in omen gradle
  props, no ada-guest.service on idc03 (provision card still backlog).
- **Pref state**: persona=ada_dev, voice_wanted=false (agents only).

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-persona-verify-r2.yml`
(commit 4486717e34b on this dispatch branch).

## spec_coverage

```yaml
spec_coverage:
  - item: "on-device verification of the row/lock/switch behavior"
    status: partial
    note: "2026-12-23 pass verified row/lock-refusal/switch-routing/persistence on vc17 verify build; this run re-verified the same code paths on the shipping 0.9.65 build + backend journals, but the on-screen UI pass is blocked — phone locked (face+PIN, Smart Lock untrusted), no adb unlock path; gated-claim success also remains human-only (fingerprint)"
```

## To finish (after unlock)

1. UI pass on 0.9.65: row renders 5 personas + lock badges + active
   badge; locked tap -> biometric gate -> cancel -> refusal; guest
   "soon".
2. Switch->routing: tap Kaewta (voice off = ungated apply) -> start
   voice -> expect /ws session on ada-kk :8007 (journalctl --user -u
   ada-kk on idc03); restore ada_dev.
3. Optional human step (~30s): tap Kaewta -> fingerprint -> speak ->
   "verified <speaker> — switched to Kaewta" + live mid-session
   switchPersona — the only sub-path that cannot be done unattended.

lessons:
  - Honor lockscreen state is checkable remotely: `dumpsys trust` (trustState/deviceLocked) + `dumpsys window` keyguard nodes — check BEFORE planning adb UI work; a locked phone wastes a session.
  - `wm dismiss-keyguard` and `input keyevent 82` do NOT bypass a secure (face+PIN) lock; `locksettings` needs --old credential; there is no adb biometric injection — gated-claim verification is human-only by design.
  - chaba-phone shipping builds come from dispatch/*-v2 branches on the dell remote, not dell/main — check `git branch -a --contains <build-hash>` before assuming which source is on-device (versionName embeds the commit: 0.9.65+0b3f671).
  - run-as works on the debuggable app even while the screen is locked (CE storage stays unlocked until reboot) — prefs/logs readable, but input taps hit the keyguard.
