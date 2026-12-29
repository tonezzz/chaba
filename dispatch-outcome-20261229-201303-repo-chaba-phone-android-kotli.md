# Dispatch outcome — chaba-phone in-app diagnostics screen (live verify)

Card: `chaba-phone-in-app-diagnostics-screen-ws-1b2266`
Dispatch: `20261229-201303-repo-chaba-phone-android-kotli` on tony-omen
Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-diag-screen-live-verify.yml`

## Result: feature is LIVE on the device — no code changes needed this dispatch

This card's implementation landed in earlier dispatches today and was
already merged, pushed, published, and self-installed on the phone
before this session started. This run verified real state end-to-end:

- **Published + installed**: update channel `version.json` serves
  vc123 `0.9.123+7782250` (gitSha `77822507` = current origin/main,
  built 2026-12-29T12:57Z). board-api `phone-status` AND the app's own
  DebugServer `/status` both report the phone running vc123 — the
  UpdateAgent self-update path worked.
- **Screen verified on-device**: Termux sshd is back (watchdog
  `ssh:ok`), so I reached the app's loopback DebugServer through
  `ssh idc03 → ssh -p8022 tony@100.92.65.6 → curl 127.0.0.1:8001`.
  `am start -n dev.chaba.phone.debug/dev.chaba.phone.MainActivity
  --es open_module diagnostics` opened the Diagnostics module;
  `/screenshot` + tesseract OCR shows it rendering per-agent status
  cards with live data: Voice off / Control WS up (last push 6m ago) /
  Heartbeat ok (`beat ok (ws-sent) ws=down batt=90% net=wifi`, event
  5m ago) / Inbox ok / Phone-cmd standby — each with event-age and
  last-seen stamps. The Diagnostics ring is provably populating in
  production.
- **Build + tests green on current main**: `~/chaba-phone` @7782250,
  `JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2
  ./gradlew :app:testDebugUnitTest` → 9 suites, **67 tests, 0
  failures** (assembleDebug already proven by the 19:57 publish run).

## Not eyeball-verified (honest remainder)

- **Event-feed rows**: the "Recent events" LazyColumn section sits
  below the fold on 720x1600 and there is no remote scroll path —
  `input swipe` → INJECT_EVENTS denied, `settings put` → denied,
  `run-as` unavailable to Termux uid. The feed reads the same
  `Diagnostics.tail()` ring whose freshness the status ages already
  prove (heartbeat event 5m, control push 6m old at capture).
- **Forced reconnect in feed within seconds**: voice ws is OFF under
  persona=guest by design, and `POST /persona` is a real lane switch
  on Tony's phone — not flipped unattended. Mechanism is code-verified:
  `VoiceSession.scheduleReconnect()` emits
  `Diagnostics.event("voice","reconnect #N in Xms")` synchronously and
  the screen re-reads on a 2s tick, so any ws bounce renders sub-second.
  Tony can eyeball the feed with one scroll on-device; everything
  upstream of those pixels is verified.

spec_coverage:
  - item: "DiagnosticsLog singleton ring buffer of connection events emitted from each agent's log points"
    status: done
    note: "agent/Diagnostics.kt (CAP=300 ring + per-source status map); instrumented in VoiceSession, ControlAgent, HeartbeatAgent, InboxAgent, PhoneCmdAgent, UpdateAgent/AppUpdate, MicVad via VoiceSession onEvent; DiagnosticsTest suite green"
  - item: "Diagnostics screen: lazy Column of event rows + per-agent status header, auto-refresh"
    status: done
    note: "ui/DiagnosticsScreen.kt LazyColumn + LaunchedEffect 2s tick; module 'diagnostics' routed in ChabaHome; LIVE-VERIFIED on device vc123 via open_module intent + screenshot OCR"
  - item: "Optional persistence of last events for post-restart forensics"
    status: done
    note: "agent/DiagnosticsPersistence.kt (PERSIST_N=20 JSON in SharedPreferences 'diagnostics'/'events'), attached from both MainActivity and ChabaService"
  - item: "No new permissions, no network calls — pure UI over existing state"
    status: done
    note: "screen reads only Diagnostics.* in-memory state; no manifest/permission/network additions in the diag commits"
  - item: "done-when: per-agent state + event feed visible; forced reconnect in feed within seconds; build green"
    status: partial
    note: "per-agent state LIVE-VERIFIED on device; build+67 unit tests green on 7782250; feed rows + literal forced-reconnect not eyeballed — feed below fold (no remote scroll) and voice ws off under guest persona; both mechanisms code-verified, ring proven populating via fresh event ages"

lessons:
  - "chaba-phone remote-UI recipe that works while Termux sshd is up: ssh idc03 → ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6, then curl 127.0.0.1:8001 with X-Debug-Token (literal in scripts/host/chaba-phone/phoneapp.py). am start CAN launch app activities as Termux uid on MagicOS — component must be dev.chaba.phone.debug/dev.chaba.phone.MainActivity (applicationIdSuffix .debug + fully-qualified class; '.MainActivity' shorthand → Error type 3)."
  - "DebugServer /screenshot returns the foreground activity PNG — pipe it back through the nested ssh and OCR with tesseract when the model can't view images; it rendered the whole diagnostics card list legibly."
  - "No remote scroll/injection on this phone: /system/bin/input swipe and settings put both SecurityException for the Termux uid — below-the-fold UI can't be screenshotted remotely; verify via status ages/data instead."
  - "phone-status 'app alive' ≠ debuggable, but the inverse held this session: watchdog ssh:ok meant the whole DebugServer path (status/logs/screenshot/cmd) was reachable — check phone-watchdog.json ssh field before declaring the device-gate."
