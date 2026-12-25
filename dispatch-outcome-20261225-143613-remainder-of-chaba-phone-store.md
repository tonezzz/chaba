# Dispatch outcome — chaba-phone-store-forward-spec-gap (attempt 5)

## Result: nest-agent port done (prior); app-side outbox verify advanced to vc100-on-device + real outage, then adb-blocked — request raised

Attempt 1 of this card died on a provider rate-limit (no work product).
This attempt installed a fresh outbox build (vc100 `0.9.100+0e8492d` —
outbox cherry-picked onto current main) on the phone via adb, ran two
radio-cut verify attempts, proved `phone-cmd status`+`location` execute
across the windows, then lost adb mid-test (wireless debugging does not
survive a radio flap) and force-stopped the app — which cannot be
restarted without adb or a human tap. Board request raised for the
re-enable; deterministic remainder scripted in the trail doc.

## What changed (this worktree)

- `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-store-forward-spec-gap-r5.yml`
  — full attempt-5 trail: build recipe, verify timeline, dead ends.
- `docs/kb/chaba-phone-nest-outbox.md` — appended app-side verify
  recipe + MagicOS radio-cut caveats (airplane-mode keeps WiFi up;
  svc cut self-restores early; adb TLS doesn't survive flap;
  force-stop = FLAG_STOPPED, WorkManager won't resurrect).

On tony-omen (NOT this repo — chaba-phone): worktree
`~/chaba-phone-outbox-v98`, branch `verify/20261225-outbox-on-v98`
(LOCAL ONLY, dispatch-guard blocks push): cherry-pick 2495a27 (outbox)
onto 9a1e2cb + commit 0e8492d fixing the orphaned music-cmd
`post("/comment")` → `Outbox.enqueue(KIND_PHONE_CMD_RESULT, ...)`.
APK: versionCode=100, sha256 1adaf907…, installed via
`adb install -r` at ~15:00 +07.

## Evidence

- vc100 live: `/phone-status` showed `version_code:100` heartbeats;
  `files/outbox.jsonl` exists in app filesDir (created by Outbox.init);
  beats flow through `Outbox.enqueue` → immediate flush when online.
- `phone-cmd: status` + `phone-cmd: location` posted 15:03 on
  honor-phone-devnest-edge-eval → nest-agent executed 15:04, results
  on card (spec's trigger step satisfied).
- TEST A1: `cmd connectivity airplane-mode enable` set the flag but
  WiFi stayed up — no outage created (documented caveat).
- TEST A2: `svc wifi disable; svc data disable` at 15:14:21 +07 = real
  cut; connectivity self-restored ~15:15-17 (before armed restore);
  app beat at 15:14:31 (~10s post-cut) almost certainly queued+flushed
  — real queue→flush event, but UNPROVEN on-device (latest-wins
  heartbeat + adb died ~15:22 before spool/logcat could be read).
- Kill-mid-queue: r.sh force-stop fired ~15:20:42 — but the queue was
  already drained (1-3min outage < beat cadence gap), so nothing was
  in-flight at kill. App now dead (FLAG_STOPPED).
- adb recovery attempts all failed: 30000-50000 port scan empty,
  mDNS n/a over tailnet, :5555 refused, adbd USB-mode only —
  wireless debugging needs the physical toggle (request raised).

## Board state

- Request `app-side-outbox-verify-is-adb-blocked-my-9db28a` open:
  (A) re-enable Wireless debugging [recommended] → deterministic pass;
  (B) just open Chaba app → beats resume, weaker evidence, partial;
  (C) close partial now.
- Progress + findings posted to card comms (15:0x, 15:1x +07).

spec_coverage:
  - item: "ALSO evaluate porting to nest-agent.py (Termux side) — same JSONL-spool pattern is ~30 lines; prevents heartbeat gaps when only Termux is alive"
    status: done
    note: "Live on device since 2026-12-24 (canonical copy in master); hardened + airtight-verified in attempt 4 (real outage flush, controlled wifi outage, SIGKILL mid-queue ordered flush). Re-confirmed live this session: nest-agent pid 15261 healthy, ~/outbox.jsonl drained, heartbeats+cmd results enqueue->flush continuously."
  - item: "VERIFY: enable airplane mode, trigger phone-cmd status + location, disable airplane mode -> queued items flush in order; kill app mid-queue -> nothing lost"
    status: partial
    note: "Termux half DONE airtight (attempt 4: real 2026-12-24 outage flush + wifi-outage enqueue->flush + SIGKILL mid-queue->respawn->ordered flush, all on-card). App half PARTIAL: vc100 outbox build installed+heartbeating; phone-cmd status+location triggered+answered 15:03/15:04; real svc-cut outage ~15:14-15:17 likely queued+flushed a beat (unproven — heartbeat is latest-wins, adb died before spool read); kill-mid-queue NOT exercised (queue drained before scheduled kill; app now force-stopped dead). Deterministic remainder (multi-kind ordered inject + kill + flush) scripted in r5 trail yml — blocked on wireless-debugging re-enable (request 9db28a)."

lessons:
  - "MagicOS airplane-mode is NOT a reliable radio cut: `cmd connectivity airplane-mode enable` set airplane_mode_on=1 but left WiFi associated (cellular off only) — beats flushed live, spool empty at kill. Always verify `dumpsys wifi | grep \"Wi-Fi is\"` after enabling; use `svc wifi disable; svc data disable` for a real cut."
  - "Wireless debugging TLS does NOT survive a radio flap: adbd reverts to USB-only and the port never returns — every radio-cut verify must assume adb is one-way (arm on-device self-restore + logcat-to-file BEFORE cutting)."
  - "`am force-stop` = FLAG_STOPPED: WorkManager keepalive will NOT resurrect the app (stopped apps don't run jobs) — only adb `am start`/install or a human tap revives it. Schedule kill-tests inside a window where adb can relaunch."
  - "Android Outbox has no multi-instance _sync (that fix was Termux-only): foreign lines appended to files/outbox.jsonl while the app RUNS get clobbered by the next rewriteFile — inject test items only while force-stopped."
  - "job-heartbeat coalesces per path — a long outage yields ONE queued beat, so 'flush in order' for the app needs synthetic multi-kind spool injection, not heartbeat count."
  - "System JDK on tony-omen is 25 — Gradle 8.9/AGP builds need JAVA_HOME=/home/tony/jdk-17.0.21.1+2 or they die with a bare '25.0.5.1' error."
