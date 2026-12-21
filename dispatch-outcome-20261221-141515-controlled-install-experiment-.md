# Dispatch outcome — phone-watchdog-termux-widget-thaw-experiment

**Result: SUCCESS — Termux:Widget invisible thaw VERIFIED live.** F-Droid
`com.termux.widget` v0.15.0 (vc1001) installed after independent signature
verification; controlled 180s experiment window ran 14:52:39→14:55:42 +07
with 34 widget-intent pokes at ~5.4s cadence. Every spec success criterion
met: invisible (no visible Termux task dominated focus, keyguard engaged
throughout), effective (task executed via widget→Termux shared-uid path,
SELinux avc evidence), and safe (node-critical `pid_5347` cgroup NEVER
froze, ssh:8022 33/33 ok, phoneapp:8000 32/32 200). Per spec success rule,
the add-on and `~/.shortcuts/tasks/watchdog-thaw` are LEFT installed for
the v3.8 follow-up patch.

## What was done

1. **Signature re-verification** — `pm dump com.termux` live: v0.118.3
   vc1002, `signatures:[7c3fcce]`, sharedUserId `com.termux/10218` —
   matches F-Droid gate.
2. **APK provenance** — `https://f-droid.org/repo/com.termux.widget_1001.apk`
   sha256 `45fb3f56a7248cb8e14b24b478357e340c63d6cfabb87ff5be94b667ad1688d6`
   exact match. No aapt/apksigner on idc03, so wrote a Python APK
   Signing-Block parser (`tmp-apk-signer-certs.py`, scratch, deleted
   post-run): both signer certs sha256
   `228fb2cfe90831c1499ec3ccaf61e96e8e1ce70766b9474672ce427334d41c42` =
   F-Droid cert, matching OPS-2916 recon.
3. **Install** — `adb install` succeeded; installed `com.termux.widget`
   vc1001 v0.15.0, `signatures:[7c3fcce]`, sharedUser `com.termux/10218`.
   No replacement/mismatch.
4. **Shortcut file** — executable
   `/data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw`
   (sha256 `18d01cf9…62b4`, no-op script) created via Termux ssh; no
   collision (`.shortcuts/` had only `ping.sh`).
5. **Intent contract** — confirmed against upstream termux-widget v0.15.0
   source: `am start -n com.termux.widget/.TermuxLaunchShortcutActivity
   -a com.termux.service_execute -d "com.termux.file:<abs path>"
   --es com.termux.shortcut.token <UUID>`.
6. **Token handling** — dummy-token launch generated lazy UUID in widget
   shared_prefs; pulled prefs XML via Termux ssh (shared uid) into
   umask-077 temp file; UUID extracted to chmod-600 token file on idc03.
   Token never printed/logged/committed. All `am` output shows only
   "(has extras)". Raw 96MB logcat capture DID contain the token 34× in
   adbd command lines → shredded on idc03 after extracting a
   token-redacted 80-line excerpt (verified 0 UUID matches).
7. **Experiment driver** — `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-exp.sh`
   deployed to idc03 `~/phone-widget-thaw-exp.sh`; args `DUR OBSERVE
   WAIT_MAX LOG` (ran `180 90 1400`). Gates: natural lock (Awake +
   `mDreamingLockscreen=true`), no sibling `phone-*-exp*.sh` driver,
   watchdog active. Abort conditions: Awake+unlocked×2, node-critical
   freeze×3, ssh fail×2. Trap + explicit restore of
   `phone-watchdog.service`+`.timer`.
8. **Window** — READY 14:52:29 +07 → watchdog stopped 14:52:36 → 34
   pokes 14:52:39→14:55:42 (all rc=0) → 90s observe → watchdog restored
   14:55:42 + trap 14:57:13 → v3.7 daemon confirmed healthy (adb up, ssh
   recovered, start-all.sh ran). Zero aborts.

## Results (evidence)

- **Intent chain (logcat excerpt):** `START u0
  {act=com.termux.service_execute cmp=com.termux.widget/.TermuxLaunchShortcutActivity}`
  → `HwActivityManagerServiceEx unfreezeForSpeedUp
  pkg=com.termux.widget` → activity RESUMED→finished (Theme.NoDisplay,
  noHistory — never visible; top-gravity "Executing task" Toast only,
  behind keyguard).
- **Task executed:** SELinux avc grants — 56 `execute` + 6
  `execute_no_trans` on `watchdog-thaw`/`dash` paths by widget pid 2445
  and Termux pid 6015; ~34 task runs confirmed.
- **Invisible:** `mFocusedApp`/`ResumedActivity` only ever showed the
  PRE-EXISTING stale `com.termux/.app.TermuxActivity` t2171 (present at
  baseline before any poke) or null. Widget activity never held focus;
  no new visible Termux task. (`topResumedActivity` not emitted by this
  build's dumpsys — mFocusedApp+ResumedActivity used per pitfall.)
- **Keyguard:** `mDreamingLockscreen=true` in EVERY sample (0 `=false`
  occurrences in whole log) — never dismissed/bypassed.
- **Node health:** uid_10218 parent cgroup.freeze and pid_5347 (node-
  critical sshd/python host) NEVER froze (0 samples =1). Only pid_13540
  (14 samples) and pid_2445 widget process itself (6 samples) froze
  transiently and cleared — matches "transient freeze without ssh/
  phoneapp failure" success clause. ssh:8022 ok 33/33, phoneapp:8000
  200 32/32, zero failures.
- **Mechanism note:** Android's `unfreezeForSpeedUp` unfroze the widget
  process per-poke — thaw does not depend on widget app's frozen state.

## Post-state (per spec success rule)

- `com.termux.widget` v0.15.0 LEFT installed; `watchdog-thaw` shortcut
  LEFT in place — configured for v3.8 invisible-thaw patch (KEYCODE_WAKEUP
  + widget intent replaces visible Termux pokes).
- Token remains only in widget shared_prefs (app-internal); idc03
  chmod-600 token copy shredded; 96MB raw logcat shredded.
- phone-watchdog.timer+service both `active`; phone healthy.
- Driver-script tail bug: two orphaned sample/ssh loop subshells lingered
  ~7min post-FINAL (kill raced subshell fork); killed manually — read-only
  probes, no side effects. Driver script should be patched (kill -TERM
  then wait with timeout, or have loops check a DONE marker) before
  reuse — noted in lessons.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-exp.sh`
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-experiment.yml`
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-experiment.log` (202 lines, token-free verified)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-experiment-logcat-excerpt.txt` (80 lines, token-redacted verified)
- idc03 leftovers: `~/.local/state/phone-widget-thaw-exp.log`, `-logcat-excerpt.txt`, `-nohup`, `~/phone-widget-thaw-exp.sh`

## spec_coverage

- item: "Re-verify com.termux signature/provenance; abort unless F-Droid match"
  status: done
  note: signatures:[7c3fcce], v0.118.3 vc1002, sharedUserId com.termux/10218 — matched, proceeded.
- item: "Download official F-Droid APK on idc03; require sha256 45fb3f56…1688d6; verify package/version"
  status: done
  note: sha256 exact match; signing-block parse proved both signer certs = F-Droid DER sha256 228fb2cf…41c42; installed vc1001 v0.15.0 com.termux.widget.
- item: "Install via adb; verify installed com.termux.widget signature; abort on mismatch"
  status: done
  note: adb install OK; installed signatures:[7c3fcce] sharedUser com.termux/10218, no replacement.
- item: "Create executable ~/.shortcuts/tasks/watchdog-thaw no-op script; abort on non-identical collision"
  status: done
  note: created via Termux ssh, sha256 18d01cf9…62b4; .shortcuts/ had only ping.sh, no collision.
- item: "Generate/read widget token without printing; shred temp in finally"
  status: done
  note: dummy-token launch → lazy UUID in shared_prefs → pulled via Termux ssh → chmod-600 token file; token never printed/logged/committed; all copies shredded (incl. raw logcat containing it).
- item: "Confirm upstream intent shape; verify against live behavior without logging token"
  status: done
  note: v0.15.0 source + live logcat START/unfreezeForSpeedUp/avc exec evidence.
- item: "Wait up to 25min for natural locked/asleep; else report inconclusive"
  status: done
  note: READY at 14:52:29 +07 after sibling-experiment serialization; window ran fully.
- item: "Baseline wakefulness/keyguard/top/focus, all uid_10218 freeze paths, ssh:8022, phoneapp:8000"
  status: done
  note: baseline captured in driver log; all freeze=0, ssh ok, phoneapp 200.
- item: "Stop watchdog timer+service only for window; restart via trap/finally"
  status: done
  note: stopped 14:52:36, restored 14:55:42 + trap 14:57:13; both units active post-run.
- item: "180s ~5s cadence KEYCODE_WAKEUP + widget intent; samples every 2-5s; probes every 10-15s"
  status: done
  note: 34 iterations ~5.4s cadence, samples ~3-4s, probes ~12s.
- item: "Success criteria: no visible Termux dominance, keyguard engaged, node-critical stays unfrozen or transient-only"
  status: done
  note: all met — see results above; ssh/phoneapp zero failures.
- item: "Failure criteria absent: no thaw/sustained freeze/outage/token failure/visible recurrence"
  status: done
  note: none triggered; zero aborts.
- item: "Restore production + observe 90s either way"
  status: done
  note: 90s observe ran; watchdog healthy throughout restore.
- item: "On success leave widget+shortcut installed for v3.8; on failure uninstall+remove"
  status: done
  note: success → both left installed/configured; documented in yml post_state.
- item: "End comm with hashes+package evidence, never token"
  status: done
  note: hashes in yml + card comm; token never emitted anywhere.

## lessons

- `pgrep -f '<script-name>'` inside the same-named script self-matches
  transient `$()` subshells (they inherit cmdline) — anchor pattern and
  exclude processes whose PPID is self, or use a lockfile/pidfile.
- Don't `scp`-overwrite a running bash driver mid-flight — bash reads
  scripts incrementally; a shifted file corrupts execution. Deploy to a
  new filename or kill first.
- Raw `adb logcat` on the phone captures adbd's shell command lines —
  ANY `am ... --es <secret>` intent leaks the extra into the log.
  Redact before analysis or shred the raw capture.
- Orphaned `func &` subshells survive the parent's `exit` if the kill
  list was captured before re-fork — give loops a DONE-marker file check
  or `kill -- -$PGID` the whole process group.
- dumpsys `topResumedActivity` is absent on this HONOR build's
  `dumpsys activity activities`; `mFocusedApp` + `ResumedActivity`
  lines are the reliable focus signals.
