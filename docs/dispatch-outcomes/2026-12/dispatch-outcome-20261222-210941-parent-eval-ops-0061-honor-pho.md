# Dispatch outcome — parent eval OPS-0061 / card honor-phone-native-app

## What this session did

Parent-eval dispatch for the Chaba Phone native-app spec. State check
showed sibling sessions had already landed Phase-0 (WS protocol spike,
OPS-3000), the repo scaffold, and v0.1.0–v0.2.1 pilot installs. This
session implemented and deployed the next unblocked milestone chunk —
**v0.3.0: the native phone-cmd channel (spec item 4) + location
heartbeat (item 5)** — and verified it live on the phone.

### Changes (repo `~/chaba-phone` on tony-omen, commit `3f772b9` on main)

- `agent/PhoneCmdAgent.kt` — Kotlin port of Termux `nest-agent.py`'s
  command channel: 60s loop probes `127.0.0.1:8000` (phoneapp) + `:8022`
  (sshd); while Termux answers it stays quiet (no double-execution);
  on takeover it polls `GET /card/honor-phone-devnest-edge-eval?
  comms_tail=40`, runs allowlisted verbs, replies `[chaba-phone]
  phone-cmd ...` via `POST /comment` (from `chaba`), and heartbeats
  `POST /job honor-x5d` every 15 min.
- `agent/DeviceOps.kt` + `MediaStoreSink.kt` — `status` (battery/wifi/
  uptime/last-fix), `location` (fresh `getCurrentLocation` → last-known),
  `photo` (headless CameraX → MediaStore `Pictures/Chaba`), `mic`
  (MediaRecorder AAC/m4a → MediaStore `Music/Chaba`), `wake`.
  `nmap|restart|exec` reply "unsupported natively" (need a shell).
- `ChabaService` — owns PhoneCmdAgent beside VoiceSession; FGS type mask
  now dynamic per granted permissions (API34+ SecurityException guard).
- `MainActivity` — requests camera/location runtime perms; first-run
  battery-optimization exemption prompt (M2 tail).
- `ToolsScreen` — "Phone-cmd self-test" button (status+location through
  the same DeviceOps code, no board writes).
- Manifest — camera/location/wifi perms + `microphone|camera|location`
  FGS types.
- Also committed the previously-uncommitted v0.2.x module UI
  (Needs You inbox, Tools, BoardApi, icons) that was already installed.

### Verified on-device (HONOR NAA-LX2 via idc03 adb)

- `assembleDebug` clean; `adb install -r` → versionCode=4 / 0.3.0.
- Permissions granted, deviceidle whitelist applied.
- Remote UI drive (keyguard dismiss + uiautomator taps): service
  started → `ChabaService` FGS up, `VoiceSession` WS ready
  (session 16fa2f18c6, Ada transcript streaming), `PhoneCmdAgent
  agent loop start` in logcat.
- Self-test: status JSON correct (80% batt, wifi .76, uptime) and GPS
  fix 4.2 m accuracy via LocationManager.
- Takeover correctly idle — Termux probes succeed, agent stays in
  standby (by design; no double-execution with nest-agent.py).

### Not verified / deferred

- Photo/mic verbs and the actual takeover path need a live
  Termux-dead exercise (or a routed test) — compile-verified only.
- M3 biometric+voice gate — not built; needs the backend
  `owner_assertion` change specced on the card.
- M4 wake-word — not built.
- Repo commit `3f772b9` is **local on omen** — omen has no GitHub auth
  for the private repo; push from tony-dell or add a deploy key.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-22-chaba-phone-v030-native-phonecmd.yml`
MDDB `chaba-phone/device-state` updated (new revision) with app state,
access paths, and the two-agent command-channel contract.

spec_coverage:
  - item: "1. VOICE LOOP: mic -> WS to ada-voice backend, AudioRecord 16kHz PCM out, PCM in -> AudioTrack; measure vs PWA baseline"
    status: done
    note: "Phase-0 spike + v0.1.0-v0.3.0 installs verified live (ws ready, Ada streaming); latency table in scripts/host/chaba-phone/ada-ws-spike-notes.md (TTFB 2.8-8.5s)"
  - item: "2. FOREGROUND SERVICE 'ChabaService': persistent notification, mic|camera|location types, survives doze; boot receiver; battery-optimization prompt on first run"
    status: done
    note: "FGS types now dynamic per granted perms; BootReceiver present; first-run exemption prompt added v0.3.0; whitelist applied on pilot via deviceidle"
  - item: "3. IDENTITY GATE: BiometricPrompt BIOMETRIC_STRONG + ~3s voice clip -> speaker_id match_file; fingerprint=gate, voice=who"
    status: not-done
    note: "M3 deferred — needs backend owner_assertion honoring (card spec update 15:34); no BiometricPrompt code yet"
  - item: "4. PHONE-CMD CHANNEL: app polls board-api itself (same phone-cmd contract), cam/mic/location capture even if Termux dies"
    status: partial
    note: "Native agent built+installed v0.3.0 with Termux-alive probe anti-double-execution; standby verified, takeover + photo/mic not yet exercised live"
  - item: "5. LOCATION: background updates -> heartbeat to /job honor-x5d (same sink as Termux agent)"
    status: partial
    note: "Heartbeat implemented (15min, takeover-gated) via LocationManager not FusedLocationProvider; fresh+last-known fix verified on-device"
  - item: "6. WAKE-WORD (phase 2): push-to-talk first, then Porcupine or server VAD"
    status: not-done
    note: "M4 not started; push-to-talk path exists via voice service toggle"

lessons:
  - board-api /comment actor set is fixed {devin,ada,chaba,tony} — device agents must post as `chaba` and disambiguate in the text prefix ([chaba-phone]).
  - Two agents polling the same card comms WILL double-execute; partition by liveness probe (native agent checks phoneapp:8000 + sshd:8022 on localhost before taking over).
  - FGS startForeground on API34+ throws SecurityException if the type mask includes a type whose runtime permission isn't granted — compute the mask from checkSelfPermission.
  - CameraX headless capture works from a plain Service via ProcessLifecycleOwner.get() as the LifecycleOwner (pass the owner, not .lifecycle).
  - Honor lockscreen can be dismissed remotely: `input keyevent 82` then swipe up — no PIN prompt observed, but re-verify per session.
  - uiautomator semantics prune fully-clipped Compose nodes — a long result string pushed the self-test card's detail/button off-screen; cap displayed text ~160 chars.
