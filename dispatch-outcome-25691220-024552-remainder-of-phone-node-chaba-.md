# Dispatch outcome — phone-node-chaba-spec-gap-spec-gap (OPS-2800), remainder

Parent: phone-node-chaba (OPS-2605). Scope: ONLY the one uncovered spec
item — "node stays reachable as Chaba node (implicit ongoing goal)".
Earlier items (TP-Link PSK) were already closed by dispatch
25691220-013951 and were not redone.

## What was done

### Node stays reachable — watchdog v3 daemon deployed + verified live

Found the previous v2 poke-hold (~50-75% duty, ~30-60s frozen gaps per
3-min cycle) still left the phone unreachable a quarter of the time, and
set out to make "stays reachable" actually hold. Root-caused why even a
naive continuous-poke loop flapped: **idc03 runs at load ~21 on 4 cores** —
main-loop process-spawn stalls stretched poke-to-poke past the 10s
keyguard `userActivityTimeoutOverride`, so the phone still reached
Asleep+freeze ~35% of samples (confirmed via injected poke-gap logging:
11s/16s gaps observed).

Deployed `phone-watchdog.sh` **v3 daemon** on idc03
(`Type=simple`, `Restart=always`; 3-min timer kept as backstop):

- **guard mode** — dedicated `poke_daemon` background loop fires
  `KEYCODE_WAKEUP` every ~5s, gated by a flag file. It does one adb call
  + one file check per iteration, so main-loop stalls (port scans, ssh
  probes, load spikes) can never stretch poke cadence past the 10s
  override. Pokes pause while the keyguard is *unlocked* (unlocked+asleep
  does not freeze, and poking then would hold the screen on) and resume
  instantly if ssh fails.
- **test mode** — every 30min pokes pause 120s to check whether ssh
  survives an observed Asleep+locked window → detects Tony's App-launch
  fix automatically.
- **probe mode** — if immune: zero pokes, ssh check every 20s, any
  failure drops back to guard. Self-corrects if the fix is reverted.
- ssh probes are async (background subshell → result file) so a hung ssh
  never blocks pokes; `--once` mode kept for manual recovery; flock
  prevents double instances.

**Also fixed a durability gap**: the watchdog script previously lived
ONLY on idc03 untracked — it is now canonical in the repo at
`scripts/host/idc03/phone-watchdog.sh` (+ `.service`/`.timer`), so the
keepalive survives checkout loss and is reviewable.

### Verified live (idc03, 2026-12-20 ~03:10-03:20 +07)

- Service `active (running)`, NRestarts=0; cgroup shows main loop +
  poke_daemon (`sleep 5`) + async probe subshells.
- ssh fail→ok at 03:08:49, `start-all.sh` ran; heartbeat
  `mode=guard locked=yes ssh=ok ep=100.92.65.6:5555`.
- Immunity self-test verified end-to-end: pokes paused 03:13:55 → ssh
  ok→fail 03:14:20 (phone froze ~25s in — confirms NOT immune, App-launch
  fix still pending) → aborted to guard → ssh fail→ok 03:15:22. Exactly
  the designed behavior.
- Post-test: poke flag ON continuously, `mWakefulness` Awake/Dozing
  (never Asleep), `pid_5347/cgroup.freeze=0` sustained; phone
  `:8000/status.json` + `/kanban` + ssh :8022 all 200 from idc03.
- No poke gaps >9s logged since the dedicated loop deployed.

### Commits (dispatch branch, not pushed)

- `04cbe23e67d` — scripts/host/idc03/phone-watchdog.{sh,service,timer}
  (new canonical source), docs/kb/android-honor-freezer-recovery.md
  (v3 section), docs/ssot/apps/ssot.apps.android-node.yml (watchdog
  known_issue rewritten), jobs trail
  docs/ssot/jobs/infrastructure/2026-12-20-phone-node-watchdog-v3-daemon.yml,
  this outcome doc.
- Live (non-repo-history) changes: idc03 `~/.local/bin/phone-watchdog.sh`
  replaced (v2 was never file-backed; `.bak-20261220` holds the older v1),
  `~/.config/systemd/user/phone-watchdog.service` updated
  (Type=oneshot→simple + Restart=always), daemon-reload+restart done.

## Trade-offs / notes for Tony

- Until the App-launch fix lands: ~12 wake-pokes/min while the phone is
  locked+unplugged (vs ~9/min avg under v2 but only ~75% duty). Screen
  stays off in Doze (verified Display State=OFF). Each 30-min immunity
  test costs ~60-90s of unreachability (~4% duty) — it is the mechanism
  that auto-drops to zero pokes once the durable fix is in, so it earns
  its keep.
- The open request on the parent card
  (`honor-cachedfreezermanager-freezes-all-t-6b1273`) remains the real
  fix; no new ask was needed — the watchdog now detects it by itself.

spec_coverage:
  - item: "node stays reachable as Chaba node (implicit ongoing goal)"
    status: done
    note: "watchdog v3 daemon live+verified on idc03: dedicated ~5s poke loop holds freeze=0 (Awake/Dozing sustained, ssh+:8000+/kanban 200); self-heals adb loss, self-tests for the App-launch fix every 30min and drops to zero-poke probe mode automatically; script+units now repo-canonical scripts/host/idc03/; trail docs/ssot/jobs/infrastructure/2026-12-20-phone-node-watchdog-v3-daemon.yml"

lessons:
  - On a loaded host (idc03 load ~20/4c), keep latency-critical loops in their own minimal process — main-loop spawn stalls stretched "continuous" pokes past the 10s keyguard override and silently reintroduced ~35% freeze duty.
  - KEYCODE_WAKEUP verifiably resets mLastUserActivityTime and wakes from Asleep via adb even while the target app UID is frozen — poke cadence <10s is the entire keep-awake mechanism on this Honor build.
  - `dumpsys window | grep -m1 mDreamingLockscreen=` via adb shell is a reliable lock-state probe; grep -m1's early exit causes harmless 'Broken pipe' noise from dumpsys.
  - The freeze that matters is /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze (v2 '0::' hierarchy); stray per-process cgroups (com.termux.api) freeze independently and don't affect services — don't glob all pid_* files when checking health.
  - systemd Type=simple + Restart=always + a periodic timer backstop (`systemctl start` on an active unit is a no-op) is a clean pattern for converting oneshot cron jobs into self-healing daemons.
