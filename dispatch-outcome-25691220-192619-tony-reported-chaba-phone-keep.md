# Dispatch outcome — phone-watchdog-v33-live-verify-deploy (attempt 2)

**Verdict: NEGATIVE — v3.3 NOT deployed; existing v3.2 protection kept and
verified healthy.** This was retry attempt 2. Attempt 1
(`dispatch/25691220-192318-...`, commit `785bd6654c0`) completed the same
live verification at 19:31–19:33 +07 after merge-sweep had already scored
it zero-commit: same NEGATIVE verdict, outcome doc, and jobs record
`2026-12-20-phone-watchdog-v33-live-verify-negative.yml` on its branch.
This session independently re-verified the mechanism AND executed the
follow-up Tony posted at 19:38 (test narrower non/less-UI thaw
candidates before closing). All candidates are permission-walled — there
is no non-UI thaw reachable from `adb shell` on this device.

## Evidence (this session, idc03 → chaba-phone)

- **adb endpoint:** `100.92.65.6:5555` (cached
  `~/.local/state/phone-watchdog.adb-endpoint`; `adb connect` →
  already-connected).
- **Device:** HONOR NAA-LX2, `ro.build.version.release`=15, SDK=35,
  MagicOS 9.0.0.354.
- **Deployed script (unchanged):** idc03
  `~/.local/bin/phone-watchdog.sh` sha256
  `1e2ecb8dccd259fcdd335251bc8320e6d26950a6ce2c8e49fd81505975323a26`
  = repo master v3.2. PR #392 head script sha256
  `7685a62ef6c6a25fa410d2da85c9ddc36e6fed35fb2b912893ef3ae22f436108`
  reviewed read-only; PR not merged.
- **Service state:** `systemctl --user is-active phone-watchdog.service`
  and `.timer` = `active` before, during, and after all testing.
- **v3.3 mechanism tests (re-confirmed):**
  - `am unfreeze --sticky com.termux` → accepted,
    `Unfreezing process com.termux (5347) sticky=true`, rc=0.
  - `am startservice -n com.termux/.app.TermuxService` → rc=255,
    `Error: Requires permission not exported from uid 10218` —
    harmless no-op as the PR predicted.
- **Decisive negative (re-confirmed + extended):** with sticky applied,
  a ~4 min NONFOCUS_THAW simulation (`am unfreeze --sticky` +
  `am startservice` every ~5 s, exactly v3.3's routine poke) ran
  19:33–19:37 +07. `cgroup.freeze` stayed 1 for ~45 s+ across ~9
  applications while Termux was backgrounded and ssh :8022 was down;
  only the v3.2 watchdog's own TermuxActivity foreground pokes cleared
  it. Honor PowerGenius/CachedFreezerManager ignores sticky unfreeze
  and re-freezes faster than the poke cadence.
- **Tony's 19:38 follow-up candidates (new this session):**
  - RunCommandService:
    `am startservice -a com.termux.RUN_COMMAND -n com.termux/.app.RunCommandService --es com.termux.RUN_COMMAND_PATH /data/data/com.termux/files/usr/bin/true --ei com.termux.RUN_COMMAND_BACKGROUND 1`
    → `Error: Requires permission com.termux.permission.RUN_COMMAND`
    (self-defined permission, not held by shell uid 2000).
  - ContentProviders (both authorities):
    `content query/call --uri content://com.termux.documents/...` →
    SecurityException (ACTION_OPEN_DOCUMENT flow required);
    `content://com.termux.files/...` → SecurityException
    (RUN_COMMAND required).
  - Direct thaw: `echo 0 >
    /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze` → Permission
    denied (system:system-owned; shell cannot write).
  - `cmd -l` shows a `powergenius` service but no shell command
    surface; com.termux has no static exported broadcast receivers;
    `com.termux.api` is a separate process/pid-cgroup and cannot thaw
    the main process where sshd lives.
  - NOTE: the 19:38 comms text was truncated mid-sentence at
    "permission-d" in the card file itself — candidate #2's exact text
    is unrecoverable; every non-UI surface reachable via `adb shell`
    was tested instead (all denied).
- **ssh result:** ssh :8022 works whenever the process is unfrozen —
  but on this build unfrozen REQUIRES `mFocusedApp`/`mCurrentFocus` =
  TermuxActivity (observed repeatedly: focus flipped to TermuxActivity
  on every v3.2 recovery poke while Tony used Telegram/Play
  Store/Devin). The spec's "ssh OK without mFocusedApp=Termux" criterion
  is NOT met by any tested path.
- **Log excerpt (v3.2 kept protecting throughout):**
  ```
  19:36:43 ssh fail->ok (mode=guard) / ssh recovered - start-all.sh
  19:37:55 ssh ok->fail (mode=guard)
  19:40:03 ssh ok->fail (mode=guard)
  19:40:24 poke gap 10s
  19:41:06 ssh fail->ok (mode=guard) / ssh recovered - start-all.sh
  19:41:35 adb endpoint 100.92.65.6:5555 dead
  19:41:42 adb up via 100.92.65.6:5555 - wake sequence
  ```
- **Cleanup:** my manual `am unfreeze --sticky` was cleared with plain
  `am unfreeze com.termux` (sticky=false confirmed). One KEYCODE_HOME
  sent during testing — normal app-switch, no state change. No files,
  flags, units, or services on idc03 were modified.
- **Rollback decision:** no rollback needed — nothing was installed or
  changed; v3.2 was never stopped.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. Inspect idc03 live phone-watchdog.log, endpoint cache, unit state, deployed script version"
    status: done
    note: "log tail, EPFILE=100.92.65.6:5555, service+timer active, deployed sha256=1e2ecb8d (v3.2/master)"
  - item: "2. Confirm adb reaches chaba-phone; record Android version, termux lru/cgroup state"
    status: done
    note: "Android 15/SDK35 MagicOS9; dumpsys lru + cgroup.freeze sampled; sshd shares pid_5347 cgroup"
  - item: "3. Test am unfreeze --sticky + TermuxService; Termux stays unfrozen after background/lock"
    status: done
    note: "sticky accepted (sticky=true), service rc=255 harmless — but Termux froze ~18s-2min after backgrounding despite sticky; 5s-cadence NONFOCUS_THAW could not hold freeze=0 (negative)"
  - item: "4. Confirm ssh :8022 OK without mFocusedApp=Termux; if sticky ignored do NOT deploy"
    status: done
    note: "ssh drops whenever frozen; every recovery observed required TermuxActivity focus; sticky proven ignored → deploy gate NOT met → no deploy, v3.2 kept"
  - item: "Deploy v3.3 (backup/install/restart/verify) — conditional on verification passing"
    status: not-done
    note: "verification failed on the real device; card forbids deploying on negative result"
  - item: "Rollback if verification/post-deploy fails"
    status: not-done
    note: "nothing deployed; no rollback required"
  - item: "Tony 19:38 follow-up: test two narrower non/less-UI thaw candidates before closing"
    status: partial
    note: "candidate 1 (RunCommandService) = permission denied; candidate 2 text truncated in card comms — tested all reachable non-UI surfaces (providers, cgroup write, broadcasts, powergenius cmd): all permission-walled; evidence on card chaba-phone-find-a-non-foreground-keepalive-8426bb"
```

## Follow-ups / trail

- Attempt-1's jobs record:
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v33-live-verify-negative.yml`
  (on branch `dispatch/25691220-192318-...`).
- This session's jobs record:
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-nonui-thaw-candidates.yml`.
- Remaining fix paths tracked on
  `chaba-phone-find-a-non-foreground-keepalive-8426bb` (filed by
  attempt-1); candidate-test evidence posted there.
- PR #392 remains open and unmerged — its v3.3 routine path is disproven
  on-device; the PR's own fallback (120 s escalation) still works but
  does not fix Tony's focus-steal complaint.

lessons:
- `am unfreeze --sticky` reapplication at 5s cadence still cannot hold Honor's freezer off — PowerGenius writes cgroup.freeze directly and re-freezes within seconds; sticky only governs AOSP CachedAppOptimizer (disabled here anyway, use_freezer=false).
- Every non-UI entry point into com.termux is permission-walled for shell uid 2000: RunCommandService + both ContentProviders need com.termux.permission.RUN_COMMAND; cgroup.freeze is system-owned; there are no exported static receivers; com.termux.api is a different pid-cgroup.
- Sibling dispatch attempts on the same card can finish after merge-sweep scores them — check `git log --all` for late-landing sibling commits before re-doing work; attempt-1's NEGATIVE verdict and jobs record were already on its branch when this session started.
- Card comms can be truncated mid-text at the API/file layer — the 19:38 follow-up lost candidate #2's exact command; when a comm looks cut off, test the plausible surface and say so rather than blocking.
- The v3.2 watchdog recovers every test-induced outage on its own — live adb probing of the phone is safe if you keep windows short and never touch the service/flags.
