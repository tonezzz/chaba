# Dispatch outcome — phone-watchdog-nonfocus-thaw-probes

Date: 2026-12-20 ~19:51–20:10 +07. Host: tony-omen. Path: tony-omen → ssh idc03 → adb 100.92.65.6:5555 (chaba-phone, Honor NAA-LX2, MagicOS 9 / Android 15, Termux 0.118.3).

## Result: WINNER FOUND — candidate (b) FileShareReceiverActivity poke VERIFIED

The exported SEND receiver `com.termux/.filepicker.TermuxFileReceiverActivity` (note: v0.118.3 has NO `.app.api.file.FileShareReceiverActivity` — that name is newer master; the filepicker component is the correct one) thaws the frozen `uid_10218/pid_5347` cgroup WITHOUT visibly stealing focus.

### Verified poke command (drop-in replacement for the v3.2 `am start -n com.termux/.app.TermuxActivity` poke)

```
adb shell 'am start -f 0x00010000 -a android.intent.action.SEND -t text/plain \
  --es android.intent.extra.TEXT "http://127.0.0.1/" \
  -n com.termux/.filepicker.TermuxFileReceiverActivity'
```

### Evidence

- **Cold freeze** (KEYCODE_SLEEP → PowerGenie froze in ~3s, even with keyguard unlocked): poke at frozen state → `cgroup.freeze` 1→0 at ~+6s (frozen-process resume latency); focus record showed the receiver for ~5s while screen was Asleep (invisible), then returned to prior app.
- **Hold test**: 30 pokes @ ~5s over ~3min while display slept → freeze stayed 0 ~90% of samples (brief 1–5s refreeze blips cleared by next poke); ssh=ok throughout; refreeze ~5–10s after pokes stop → cadence must stay ≲10s (watchdog's 5s fits).
- **Real in-use scenario** (Tony actively using the Devin app, `ai.cognition.devin/.MainActivity` focused, Awake, frz=1): poke → frz=0 at **t+1s**, `mFocusedApp` stayed on the Devin app at all 8 samples, ssh ok ×3 — zero visible disruption. This also served as live restore: phone left unfrozen, ssh healthy, user's app still focused.
- Receiver is `noHistory`+`excludeFromRecents`; it startService's TermuxService with the url as EXTRA_ARGUMENTS — our no-op `termux-url-opener` makes it finish immediately.

### Probe outcomes (all four spec items)

1. **run-as**: `run-as: package not debuggable: com.termux` — dead.
2. **FileShareReceiverActivity poke**: works (above). Required prep persisted on phone: `~/bin/termux-url-opener` no-op script (700, u0_a218) — created per spec; nothing pre-existing was overwritten.
3. **Wake-lock/service-state**: dead end — TermuxService already `isForeground=true` + `termux:service-wakelock` PARTIAL held ~continuously; PowerGenie freezes anyway. No shell lever remains.
4. **PowerGenie surface**: read-only — `cmd powergenius` has no shell implementation; `dumpsys powergenius -a` shows `mExemptPkgList` (UI-managed "App launch" DB, com.termux absent) and com.termux already in `mStandbyUnprotectedApps` (ignored). `am freeze` NPEs on this build — not a usable harness.

### Ranked verdict for v3.4

- **(b) FileShareReceiverActivity poke — adopt.** Swap the poke string in `phone-watchdog.sh` `poke()`/`poke_daemon`; keep ~5s cadence; `KEYCODE_WAKEUP` not required for thaw (optional for parity). Keep the `termux-url-opener` no-op on the phone (removal = `rm ~/bin/termux-url-opener`).
- (a) impossible, (c) already maxed, (d) unnecessary.

Caveats: each `am start` is user activity → keeps `mWakefulness=Awake` during poke holds (same as today's KEYCODE_WAKEUP pokes — not worse). Cold-frozen resume can hold the receiver as mFocusedApp ~5s, but only while screen is Asleep → invisible; an awake+unlocked user could see a brief Termux-branded flash (not visually verified). Untested: poke behavior if the url-opener no-op is removed.

spec_coverage:
  - item: "1. Determine whether installed Termux is debuggable (run-as); if yes test service start/thaw; if denied record and move on"
    status: done
    note: "run-as denied (not debuggable) — recorded; no further run-as path exists"
  - item: "2. FileShareReceiverActivity exported-activity poke with termux-url-opener no-op; measure cgroup.freeze/ssh/focus; determine visible UI impact; use correct component name"
    status: done
    note: "correct component = .filepicker.TermuxFileReceiverActivity; no-op created; thaw verified cold+hold+in-use; focus steal = none observed in-use"
  - item: "3. Wake-lock state: TermuxService foreground?, termux-wake-lock held?, effect on time-to-freeze"
    status: done
    note: "FGS+wakelock already held continuously; freeze occurs anyway — dead end documented"
  - item: "4. Read-only PowerGenie surface: cmd -l, dumpsys/settings for exemption or nondestructive command"
    status: done
    note: "no shell cmd, dump-only, mExemptPkgList UI-managed — no adb path"
  - item: "Done-condition: ranked verdict for v3.4 candidates (a)-(d) with exact commands"
    status: done
    note: "verdict above; full evidence in docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-nonfocus-thaw-probes.yml"

verify: |
  On idc03: `~/platform-tools/adb -s 100.92.65.6:5555 shell 'am start -f
  0x00010000 -a android.intent.action.SEND -t text/plain --es
  android.intent.extra.TEXT "http://127.0.0.1/" -n
  com.termux/.filepicker.TermuxFileReceiverActivity'` then
  `cat /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze` → 0 and
  `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 true` → ok.
  Freeze-state sampler used: `for f in /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do cat $f; done`.

lessons:
  - "Termux 0.118.3's exported share receiver is com.termux/.filepicker.TermuxFileReceiverActivity (noHistory) — the .app.api.file.FileShareReceiverActivity name only exists on newer master; always resolve via `dumpsys package com.termux` resolver tables."
  - "PowerGenie CachedFreezerManager freezes the Termux UID cgroup ~3s after display sleep even with keyguard UNLOCKED — 'locked' is not required for freeze; watchdog poke gating on LOCKED!=no may miss unlocked-asleep freezes (observed live 19:55)."
  - "A noHistory receiver activity start thaws a frozen app cgroup in ~1s warm / ~6s cold WITHOUT holding mFocusedApp — better poke target than TermuxActivity for non-disruptive watchdogs."
  - "`am freeze <pkg>` NPEs in CachedAppOptimizer on MagicOS 9 — cannot be used as a freeze harness; reproduce freezes with `input keyevent KEYCODE_SLEEP` (~3s to freeze)."
  - "~/bin/termux-url-opener no-op on chaba-phone is load-bearing for the FileReceiver poke — do not delete if v3.4 adopts it."
