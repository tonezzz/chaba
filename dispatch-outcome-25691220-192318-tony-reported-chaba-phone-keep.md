# Dispatch outcome — phone-watchdog-v33-live-verify-deploy (OPS-2866)

**Verdict: NEGATIVE — do not deploy v3.3.** Live verification on the real
device shows Honor MagicOS 9 / PowerGenius ignores `am unfreeze --sticky`:
com.termux froze ~18s after being backgrounded *with sticky=true applied*,
sshd (same cgroup) froze with it, and ssh :8022 dropped. Per the card's own
gate ("if Honor/PowerGenius ignores sticky unfreeze, do NOT deploy as a
success"), nothing was deployed and no rollback was needed — idc03 still
runs v3.2, which stayed active and recovered every outage my tests caused.

## Evidence

- **adb endpoint:** `100.92.65.6:5555` (cached in
  `~/.local/state/phone-watchdog.adb-endpoint` on idc03; `adb connect`
  reported already-connected, `get-state`=device).
- **Device:** HONOR NAA-LX2, `ro.build.version.release`=15, SDK=35.
- **Deployed script (unchanged):** idc03 `~/.local/bin/phone-watchdog.sh`
  sha256 `1e2ecb8dccd259fcdd335251bc8320e6d26950a6ce2c8e49fd81505975323a26`
  — identical to repo master v3.2. v3.3 candidate (PR #392 head
  8ffdcb8eacf) sha256 `7685a62ef6c6a25fa410d2da85c9ddc36e6fed35fb2b912893ef3ae22f436108`
  was fetched read-only for review; local ref deleted, PR not merged.
- **Service state:** `systemctl --user is-active phone-watchdog.service` =
  `active` before, during, and after testing.
- **Mechanism tests:**
  - `am unfreeze --sticky com.termux` → accepted,
    `Unfreezing process com.termux (5347) sticky=true`, rc=0.
  - `am startservice -n com.termux/.app.TermuxService` → fails harmlessly
    as predicted: `Error: Requires permission not exported from uid 10218`,
    rc=255 (absorbed by `|| true`; effectively a no-op poke).
  - Neither command altered `mFocusedApp`.
- **Freezer test (the decisive one):** sticky applied, `KEYCODE_HOME`
  backgrounded Termux → `/sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze`
  went 0→1 within ~18s while phone was Awake/unlocked; second freeze cycle
  repeated with `ai.cognition.devin` foreground (Tony actively using the
  phone). ssh probe failed during both freezes.
- **Unfreeze-doesn't-thaw:** with freeze=1, both `am unfreeze com.termux`
  and `am unfreeze --sticky com.termux` printed success yet
  cgroup.freeze stayed 1; only the running v3.2 watchdog's
  TermuxActivity foreground pokes cleared it (fail→ok at 19:27:17 +07).
- **Extra negative signals:** com.termux is already on the deviceidle
  whitelist and standby bucket 5, yet still frozen; `cmd powergenius` has
  no shell interface at all.
- **Log excerpt (v3.2 still protecting throughout):**
  ```
  19:26:22 ssh ok->fail (mode=guard)
  19:27:17 ssh fail->ok (mode=guard) / ssh recovered - running start-all.sh
  19:27:20 immunity test: pokes paused for 120s
  19:27:39 ssh ok->fail (mode=test) / immunity test aborted - guard resumes
  19:28:36 ssh fail->ok (mode=guard)
  19:29:43 ssh ok->fail (mode=guard)
  ```
  (The continuing ok→fail flapping is the pre-existing condition Tony
  reported — unchanged by this session.)
- **Rollback decision:** no rollback needed — nothing was installed,
  restarted, or modified on idc03. Only adb shell probes and a throwaway
  `/tmp/sticky-test.sh` sampler were run; no state files or flags touched.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. Inspect idc03 live phone-watchdog.log, endpoint cache, unit state, deployed script version"
    status: done
    note: "log tail, EPFILE=100.92.65.6:5555, service active, deployed sha256=v3.2/master"
  - item: "2. Confirm adb reaches chaba-phone; record Android version, termux lru/cgroup state"
    status: done
    note: "Android 15/SDK35; lru + cgroup.freeze sampled throughout; sshd in pid_5347 cgroup"
  - item: "3. Test am unfreeze --sticky + TermuxService; Termux stays unfrozen after background/lock"
    status: done
    note: "sticky accepted, service fails harmlessly (rc=255), focus unchanged — but Termux FROZE ~18s after backgrounding despite sticky=true (negative)"
  - item: "4. Confirm ssh :8022 OK without mFocusedApp=Termux; if sticky ignored do NOT deploy"
    status: done
    note: "ssh dropped during freezes; sticky proven ignored → deploy gate NOT met → no deploy"
  - item: "Deploy v3.3 (backup/install/restart/verify) — conditional on verification passing"
    status: not-done
    note: "verification failed; card explicitly forbids deploying on negative result"
  - item: "Rollback if verification/post-deploy fails"
    status: not-done
    note: "nothing deployed; no rollback required"
```

## Follow-ups

- Filed a follow-up card for the remaining fix paths (Honor UI app-launch
  setting is Tony-only; `cmd powergenius` has no shell interface).
- Job record: `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v33-live-verify-negative.yml`.

lessons:
- `am unfreeze --sticky` is accepted on MagicOS 9/Android 15 but PowerGenius force-freezes anyway — sticky only governs AOSP CachedAppOptimizer, not Honor's freezer; and `am unfreeze` never thaws an already-frozen process on this build (only foregrounding does).
- sshd on chaba-phone lives inside the com.termux app cgroup (`/proc/<sshd>/cgroup` = `0::/uid_10218/pid_<termux>`) — freezing the app process freezes ssh; watch `pid_<main>/cgroup.freeze` as the single health signal.
- Live-verifying poke-path changes on this phone causes real ssh outages each cycle — keep test windows short and let the running v3.2 watchdog recover between trials; it did, every time.
- `dumpsys window | grep -m1 mFocusedApp` + `mDreamingLockscreen` + `dumpsys power mWakefulness` are the three cheap state probes; `dumpsys activity lru` flag letters are noisy, prefer cgroup.freeze for ground truth.
