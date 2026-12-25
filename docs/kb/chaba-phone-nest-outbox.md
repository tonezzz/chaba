# nest-agent.py durable outbox (card chaba-phone-store-forward)

Status: **APPLIED on-device 2026-12-24** — `~/nest_outbox.py` +
patched `~/nest-agent.py` live on chaba-phone (backup
`~/nest-agent.py.bak-20261224`). Verified: heartbeat + phone-cmd
results enqueue → spool → ordered flush (spool drains to 0 lines,
`cmd result enqueued`/`heartbeat enqueued` in nest-agent.log).

## Airplane-mode verify recipe (learned 2026-12-24 — do NOT improvise)

On MagicOS/Android 15, from idc03 `~/platform-tools/adb`:

- `settings put global airplane_mode_on 1` sets the FLAG only —
  radios stay up. The flag is a mirror, not the control.
- `am broadcast -a android.intent.action.AIRPLANE_MODE` is a
  protected broadcast — denied even for shell uid 2000.
- **`adb shell cmd connectivity airplane-mode enable` is the working
  toggle** (ConnectivityService path). Disable with
  `cmd connectivity airplane-mode disable`.
- Arm a self-restore BEFORE enabling (adb dies with the radios):
  `adb shell 'cat > /data/local/tmp/r.sh <<EOF ... EOF; chmod 755 ...'`
  then `adb shell 'setsid /data/local/tmp/r.sh </dev/null >/dev/null 2>&1 &'`
  where r.sh sleeps then runs `cmd connectivity airplane-mode disable`.
  A `settings put ... 0` restore is a NO-OP — this exact mistake left
  the phone dark ~15min on 2026-12-24 until physical toggle.
- Equivalent lighter cut: `svc wifi disable` + `svc data disable`
  (restorable via `svc wifi enable`/`svc data enable`) — kills
  tailnet+board-api but is the documented MacroDroid-equivalent path.

## What exists

- `scripts/host/chaba-phone/nest_outbox.py` — stdlib-only JSONL spool,
  mirror of the Android `dev.chaba.phone.agent.Outbox` (chaba-phone
  branch `dispatch/20261223-store-forward`, commit 732b546).
- Same semantics both sides: `~/outbox.jsonl` spool, ordered flush,
  30s→×2→30min backoff, battery <15% defer (termux-battery-status),
  cap 200 evicting oldest telemetry→heartbeat→board-event→location,
  phone-cmd-result never dropped, UUID idempotency keys
  (`request_id` on /comment, `idem` on /job — board-api dedupes both).

## Apply steps (EXECUTED 2026-12-24 — kept for reference/re-apply)

1. `scp scripts/host/chaba-phone/nest_outbox.py tony@100.92.65.6:~/nest_outbox.py`
   (from idc03: `scp -i ~/.ssh/id_ed25519_phone -P 8022`).
2. In `~/nest-agent.py`:
   - `from nest_outbox import Outbox` and `outbox = Outbox()` near the
     other globals; `outbox.start()` once at agent start (before the
     main loop — the flush thread is a daemon).
   - Replace every board-bound POST (`requests.post`/`urllib` to
     idc03.taila0626a.ts.net:10000 `/job`, `/comment`, `/respond`,
     `/action`) with `outbox.enqueue(kind, path, payload)`:
     - heartbeat /job honor-x5d posts → `enqueue("job-heartbeat", "/job",
       body, coalesce=True)` — coalesce keeps only the newest queued beat.
     - `phone-cmd:` result comments → `enqueue("phone-cmd-result",
       "/comment", body)` — never dropped, deduped by request_id.
     - location pings → `enqueue("location-ping", "/job", body)`.
     - periodic telemetry batches (if any) → `enqueue("telemetry-batch",
       ...)` — first to be evicted at cap.
   - Leave GETs (command polling, /board reads) direct — reads don't queue.
   - Optional: expose `outbox.stats()` in the `status` command output,
     same as the app's `outbox{}` section in `phone-cmd status`.
3. Restart via `svc.sh` (or `bash ~/start-all.sh`) and verify:
   - `tail -f ~/outbox.jsonl` shows appends; `ls -la ~/outbox.jsonl`
     drains to 0 lines after flush.
   - Airplane-mode test: enable airplane mode, run `phone-cmd status`
     + `phone-cmd location` from a card comm, disable airplane mode →
     queued items flush in order; `kill %1` mid-queue → restart →
     nothing lost (spool replays, idempotency keys dedupe).

## App-side (chaba-phone APK) verify recipe (learned 2026-12-25 — attempt 5)

The same spool/flush semantics live in the app's
`dev.chaba.phone.agent.Outbox` (filesDir/outbox.jsonl, JSONL, same
kinds/idem keys). Verify build: cherry-pick outbox commit onto current
main — vc100 `0.9.100+0e8492d` on tony-omen worktree
`~/chaba-phone-outbox-v98`, branch `verify/20261225-outbox-on-v98`
(LOCAL ONLY — reproduce: `git worktree add` at main tip +
`git cherry-pick 2495a27` + convert any NEW direct `post("/comment")`
calls the cherry-pick orphaned — main's music-cmd verb needed
`Outbox.enqueue(KIND_PHONE_CMD_RESULT, PATH_COMMENT)`; build with
`JAVA_HOME=~/jdk-17.0.21.1+2 ./gradlew :app:assembleDebug` — system
JDK 25 breaks Gradle 8.9).

- Observe the spool without root: `adb shell run-as
  dev.chaba.phone.debug cat files/outbox.jsonl` (debug build).
- Beats are 5-min cadence and job-heartbeat COALESCES per path — a
  long outage yields ONE queued beat, not many. Multi-kind ordering
  proof needs spool injection while the app is STOPPED:
  `am force-stop` then append Item lines
  `{id,kind,path,payload,created_at,attempts,last_error}` via
  `run-as ... sh -c 'cat >> files/outbox.jsonl'`, relaunch → init
  restores → ordered flush. Injecting while RUNNING gets clobbered
  by the next rewriteFile (no _sync adoption on the Android side).
- App-side phone-cmd-result/location-ping are TAKEOVER-GATED
  (PhoneCmdAgent only polls/execs when Termux :8000+:8022 both refuse)
  — while nest-agent lives, only job-heartbeat queues autonomously.

### Radio-cut caveats (MagicOS, learned the hard way 2026-12-25)

- `cmd connectivity airplane-mode enable` set airplane_mode_on=1 but
  WiFi STAYED UP (cellular off only) — NOT a reliable outage on this
  device state. Verify `dumpsys wifi | grep "Wi-Fi is"` after enabling.
- `svc wifi disable; svc data disable` from adb shell IS a real cut
  (no rmnet iface exists; data_state=disconnected) — but connectivity
  self-restored in ~1-3min BEFORE the armed `svc ... enable` fired
  (mechanism unknown — possibly OS wifi auto-recovery). For a longer
  window use `termux-wifi-enable false` + scheduled
  `termux-wifi-enable true` on-device (proven 170s+ by attempt-4).
- adb dies with the radios — ALWAYS arm a setsid self-restore script
  at /data/local/tmp BEFORE cutting (`sleep N; svc wifi enable; svc
  data enable`). Wireless debugging does NOT survive the flap: adbd
  reverted to USB-only and the TLS port never came back — recovery
  needs the physical Settings toggle again.
- `am force-stop` puts the app in FLAG_STOPPED — WorkManager
  keepalive will NOT resurrect it (stopped apps don't run jobs).
  Only `am start`/install (adb shell) or a human tap revives it.
  Plan kill-tests so the app can be relaunched in the same window.
- **Best radio cut on this device: `termux-wifi-enable false`**
  (Termux:API, confirmed present) — WiFi is the sole uplink (no
  rmnet iface), so this is a full outage AND the restore is
  scheduled on-device (`setsid sh -c 'sleep N; termux-wifi-enable
  true' &` + `termux-wake-lock`) — survives adb death completely.
  Preferred over `svc wifi|data disable` (self-restored early,
  mechanism unknown) and airplane-mode (unreliable, see above).
- After ANY radio flap, wireless debugging comes back WEDGED, not
  absent: adbd listens on a (possibly new) port — TCP connects but
  the TLS handshake fails for every host (`adb devices` shows
  `offline`, `adb connect` says "failed to connect"). Only a
  physical Settings OFF→ON toggle re-arms it, and the port
  ROTATES each toggle (43931 → 39805 → 41193) — always re-scan
  30000-50000, don't reuse the old port. Budget one Tony-toggle
  per radio-cut verify.
- `am start` component gotcha: applicationId is
  `dev.chaba.phone.debug` but the launcher activity's package is
  `dev.chaba.phone` — correct form is
  `am start -n dev.chaba.phone.debug/dev.chaba.phone.MainActivity`.
  `.MainActivity` shorthand fails with "Activity class does not
  exist". Confirm via `cmd package resolve-activity --brief
  -a android.intent.action.MAIN -c android.intent.category.LAUNCHER`.
- Verify builds are fragile on a live phone: the app was observed
  self-updated to vc103/0.9.82+5297811 (persona-icon-menu-v2
  branch, NO outbox) mid-verify — always check `/phone-status`
  `version_code` before trusting a run, and reinstall with
  `adb install -r -d` (downgrade flag needed when vc regresses).
- App-side Outbox internals (from Outbox.kt, vc100): flush debounce
  1.5s after enqueue/init, then strictly sequential sends (~RTT
  each); 4xx→POISON rotates item to back (never drops, retries
  later); RETRYABLE bumps `attempts`+`last_error` in the spool
  file (visible via run-as); job-heartbeat coalesces per path at
  enqueue time but injected file lines bypass coalescing; beats
  go WS-FIRST (ControlAgent.sendBeat) and only hit the outbox when
  ws_state=down — a live voice WS means beats never touch the
  spool.

## Caveats

- Integration points used (live file read 2026-12-24): `from
  nest_outbox import Outbox` + `outbox = Outbox()` after the constants,
  `outbox.start()` in `main()` after `single_instance()`, heartbeat
  POST → `enqueue("job-heartbeat", "/job", body, coalesce=True)`,
  phone-cmd result POST → `enqueue("phone-cmd-result", "/comment",
  body)`, `"outbox": outbox.stats()` added to `status_blob()` so
  `phone-cmd: status` reports queue depth. Backup:
  `~/nest-agent.py.bak-20261224`.
- `/respond` and `/action` are user-initiated writes — keep them direct
  (they need the live response); only agent-initiated posts queue.
- The app-side Outbox and this module share the spool FILENAME
  (`outbox.jsonl`) but live in different homes (app filesDir vs ~/) —
  no collision.
