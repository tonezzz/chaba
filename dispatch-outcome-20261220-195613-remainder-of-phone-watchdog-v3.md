# Dispatch outcome — remainder-of-phone-watchdog-v33 (spec-gap pass)

**Verdict: v3.3 remains NOT deployed; v3.2 protection live and healthy.
The last untested thaw candidate (Tony's 19:43 FileShareReceiver
probe) is now exhausted — it thaws but steals TermuxActivity focus
persistently, so it fails the "non-UI / no focus steal" requirement.
All spec items are now resolved to a final answer: deploy gate never
met, no rollback needed, follow-up candidates complete.**

## What this session did

Live work on idc03 → chaba-phone (HONOR NAA-LX2, Android 15/SDK35,
MagicOS 9; adb `100.92.65.6:5555`; ssh :8022 tailnet-only — LAN
192.168.2.78:8022 timed out):

- Re-verified live state: idc03 `phone-watchdog.service`+`.timer`
  `active`; deployed `~/.local/bin/phone-watchdog.sh` sha256
  `1e2ecb8d…` = v3.2/master; watchdog actively recovering real
  outages (`ssh fail->ok` + `start-all.sh` at 19:58:46, heartbeat
  ticks continuing). PR #392 untouched, v3.3 script never installed.
- Ran the **FileShareReceiver probe** — the one candidate left
  untested when attempt-2 ended (Tony's 19:43 comms authorized a
  reversible no-op `termux-url-opener`; the file already existed,
  created 19:54 +07, content exactly the authorized
  `exit 0` script — left in place, flagged below):
  - `am start -a android.intent.action.SEND -t text/plain
    --es android.intent.extra.TEXT "https://example.com" -n
    com.termux/.filepicker.TermuxFileReceiverActivity`
  - **Thaw: YES** — fired while
    `cgroup.freeze=1` (confirmed frozen ~48 s after KEYCODE_HOME);
    freeze flipped 1→0 within ~2 s.
  - **Focus steal: YES, persistent** — TermuxFileReceiverActivity
    held focus ~1 s, then `com.termux/.app.TermuxActivity` took
    `mFocusedApp`/`mCurrentFocus` and held it ≥20 s with no
    auto-return (1 Hz sampling). Same failure mode as v3.2.
  - Post-thaw PowerGenius re-froze within ~25 s (freeze flapped
    0→1→0); com.termux.api `termux:service-wakelock` ACQ/REL churn
    (~10–30 s cadence in dumpsys power) correlates with the thaw —
    wakelock acquisitions mark the process important to the freezer.
  - ssh :8022 recovered OK after thaw (SSH_OK on tailnet IP).
- Cleanup: probes only (KEYCODE_HOME ×1, am start ×2, adb reads).
  Phone left with TermuxActivity focused — same state the watchdog's
  own recovery produces. No idc03 files/services/flags touched; the
  pre-existing no-op opener was not created or modified by me.

## Decision

- **Deploy v3.3: NO.** The deploy gate ("ssh OK without
  mFocusedApp=Termux" / non-UI thaw that holds) is disproven on-device
  by two independent sessions plus this probe. Deploying would ship a
  routine path that cannot work on Honor PowerGenius.
- **Rollback: not applicable** — nothing was ever installed; v3.2
  ran continuously.
- **Follow-up candidates: exhausted.** Every adb-reachable surface
  into com.termux is now tested: sticky unfreeze (ignored),
  TermuxService/RunCommandService/both ContentProviders (permission
  -walled), direct cgroup write (denied), broadcasts (none exported),
  com.termux.api (different cgroup), FileShareReceiver SEND (thaws
  but persistent focus steal). No non-UI keepalive exists on this
  build; remaining paths are on
  `chaba-phone-find-a-non-foreground-keepalive-8426bb` (Honor UI
  settings = Tony-only).

## Evidence index

- Jobs record (this session):
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-filereceiver-thaw.yml`
- Prior jobs records (merged):
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v33-live-verify-negative.yml`,
  `…-nonui-thaw-candidates.yml`
- Attempt-2 outcome doc:
  `dispatch-outcome-25691220-192619-tony-reported-chaba-phone-keep.md`
- Card comms carry the live probe narrative (20:02 freeze→thaw→focus
  timeline).

## Flags for Tony

- `~/bin/termux-url-opener` on the phone is a no-op (`exit 0`)
  created 19:54 +07 — if that was your probe artifact, fine; if not,
  delete it to restore default URL handling. It makes termux:// shares
  silently do nothing.
- The freeze/thaw flapping + wakelock churn suggests com.termux.api's
  wake-lock service is what intermittently keeps sshd alive — worth
  noting on the keepalive card.

spec_coverage:
  - item: "Deploy v3.3 (backup/install/restart/verify) — conditional on verification passing"
    status: not-done
    note: "verification negative on-device (sticky ignored, all non-UI paths walled, FileShareReceiver steals focus); spec forbids deploy on negative — v3.2 sha256 1e2ecb8d still live"
  - item: "Rollback if verification/post-deploy fails"
    status: not-done
    note: "nothing deployed or changed on idc03; no rollback required or performed"
  - item: "Tony 19:38/19:43 follow-up: test narrower non/less-UI thaw candidates before closing"
    status: done
    note: "all candidates exhausted incl. FileShareReceiver SEND probe — thaws frozen process in ~2s but TermuxActivity holds focus ≥20s; jobs record 2026-12-20-phone-watchdog-filereceiver-thaw.yml"

lessons:
- The last "maybe" surface (exported TermuxFileReceiverActivity + no-op termux-url-opener) does thaw a frozen com.termux in ~2 s — but it routes through TermuxActivity and holds foreground ≥20 s, so it is v3.2's focus steal with extra steps; probe intent: `am start -a android.intent.action.SEND -t text/plain -n com.termux/.filepicker.TermuxFileReceiverActivity`.
- Honor's freezer state is observable live at `/sys/fs/cgroup/uid_10218/pid_<pid>/cgroup.freeze` and flaps 0↔1 on ~25 s scales when com.termux.api's `termux:service-wakelock` churns — single readings mislead; poll at 1–2 s when attributing a thaw.
- ssh to the phone is tailnet-only in practice: 100.92.65.6:8022 works, 192.168.2.78:8022 timed out from idc03 this session.
- A sibling/parallel actor created the authorized no-op `termux-url-opener` at 19:54 before this session ran — check file mtime before "creating" probe artifacts; flag pre-existing ones in the outcome instead of duplicating.
