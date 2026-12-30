# Dispatch outcome — chaba-phone diagnostics done-when (gen-2 spec-gap)

Card: `chaba-phone-in-app-diagnostics-screen-ws-1b2-spec-gap-f7c265`
Dispatch: `25691230-085023-remainder-of-chaba-phone-in-ap` on tony-dell
Trail: `docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-diag-donewhen-recheck.yml`

## Result: re-verified — item remains blocked on operator decision; no code changes needed or possible from this lane

The single uncovered item is the parent done-when. This run re-verified
live state and re-exhausted every remote path to the Diagnostics ring on
the running build (vc123 = `0.9.123+7782250` = chaba-phone `origin/main`).

### Fresh live state (2026-12-30 ~09:00 +07)

- Phone on tailnet, app heartbeat fresh, `vc123`, `input_mode=ptt`,
  battery 97% charging, uptime ~2.3h clean. `ws_state=down` is BY DESIGN
  (voice is armed-only; `voice_armed` stale-clears >10min after last
  activity — VoiceSession is null, not failing).
- **NEW reachability found**: phoneapp `:8000` is ALIVE over tailnet even
  with sshd `:8022` dead → `GET http://100.92.65.6:8000/app/ping` and
  `/app/status` reach the app's DebugServer (`127.0.0.1:8001`) through
  phoneapp.py's `/app/*` proxy. `/app/status` confirms version/persona/
  input_mode live. `/app/screenshot` → 409 (no foreground activity).
- nest-agent.py `exec` channel alive (probe replied ~60s): `run-as`
  absent, `/data/data/dev.chaba.phone.debug/shared_prefs/` permission
  denied, `logcat` own-uid only — the persisted Diagnostics ring is NOT
  remotely readable on vc123 by any channel.
- `POST /app/persona` would force a real voice-ws reconnect but calls
  `PersonaBus.arm()` → `voice_armed=true` with NO remote disarm on vc123
  (mic capture hot but ptt-gated, Ada session stays connected) — a
  spend/device-state side effect, not taken unilaterally.
- ControlAgent has no client-side kick on vc123; Termux `svc`/`cmd`
  network toggles are silent no-ops; `am start` confirmed blocked again
  (`assertPackageMatchesCallingUid`, uid=10218 vs com.android.shell).

### Already-done parts (evidence, not re-done)

- Per-agent state + feed: verified live on device — adb uiautomator dump
  + input swipe (dispatch 20261230-055252 ~06:44) and screenshot OCR
  (20261229-201303 ~20:20): status cards (voice/ctrl/hb/inbox/phonecmd/
  update/vad) + scrolling event rows (`[hb] beat ok`, `[ctrl] push …`).
- Reconnect events DO land in the feed: persisted ring observed live
  containing `reconnect #1 in 1000ms`, `closing code=1000 service stop`
  (055252); every ws transition calls `Diagnostics.event` synchronously
  (VoiceSession.kt:392-424, ControlAgent.kt:109-128) and the screen
  re-reads the ring on a 2s tick (DiagnosticsScreen.kt:83-99).
- Build green: assembleDebug + testDebugUnitTest green on merged tree
  f8d0914→7782250 (61/61 tests, omen) and on the vc124 branch tree
  (9 classes, 0 failures, tony-dell); vc123 is the published running build.

### The one unproven link

"a forced reconnect appears in the feed within seconds" — never observed
end-to-end on the live build: vc123 has no remote ring read and no remote
UI nav, so a forced reconnect cannot be produced AND seen remotely. The
clean completion path is vc124 = `dispatch/20261230-diag-cmd @ 0f159dc`
(verified clean on `origin/main@7782250`, present on tony-dell
`~/chaba-phone-dispatch` + mn01): `phone-cmd diag` dumps the ring via
card comms, `phone-cmd bounce` forces a ControlAgent reconnect over the
free ctrl ws (no voice arming), plus the sherpa-onnx R8 keep that fixes
the vc123 wake-mode crash-loop. Merge+publish is operator-gated —
parent request `diag-bounce-branch-0f159dc-is-built-test-c72fb3` still
open; tony-omen offline ~2h (only host with update-compatible
debug.keystore). Board request `forced-reconnect-feed-verification-on-vc-e2da81`
raised on this card with the unblock options.

spec_coverage:
  - item: "done-when: Diagnostics shows per-agent state + feed; forced reconnect in feed within seconds; build green"
    status: partial
    note: "per-agent state+feed verified live on vc123 (uiautomator/screenshot, prior dispatches); build green verified (61/61 merged tree, vc123 running); forced-reconnect-in-feed NOT verified end-to-end — vc123 has no remote ring read or UI nav (all channels re-exhausted this run, trail yml); clean path = vc124 0f159dc diag/bounce awaiting merge+publish decision (requests open on parent + this card)"

lessons:
  - "phoneapp :8000 can be alive over tailnet while sshd :8022 is dead — phoneapp.py's /app/* proxy still reaches the app DebugServer (127.0.0.1:8001) with token baked in; check http://<phone>:8000/app/ping before declaring the debug plane dead."
  - "vc123 remote surface is fully mapped now: /app/{ping,status,logs,crashlog,screenshot,cmd,persona} — cmd allowlist is status|location|photo|mic|wake|revive only; persona switch arms voice (no remote disarm); nothing reads the Diagnostics ring."
  - "Termux exec (uid u0_a218) cannot read /data/data/<app>/, has no run-as, logcat is own-uid only, and /system/bin/am start fails assertPackageMatchesCallingUid — app-private state is unreachable without adb or an app-side verb (which is what 0f159dc's diag/bounce adds)."
  - "ws_state=down in heartbeat is NOT a fault when input_mode=ptt and voice_armed stale-cleared — voice is armed-only by design; check persona/input_mode before treating it as a reconnect loop."
