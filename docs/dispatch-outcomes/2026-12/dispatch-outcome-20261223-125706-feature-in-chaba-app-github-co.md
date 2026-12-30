# Dispatch outcome — chaba-phone-vad-gate (OPS-3129)

## Result

Implemented on-device VAD gating in chaba-phone's VoiceSession capture
path. Code complete, built, and unit-tested on tony-omen; committed as
`dispatch/20261223-vad-gate` @ `700c6db` in clone `~/chaba-phone-vad`
(vc11/0.9.0). **git push was blocked by dispatch-guard** — the branch
lives on omen and needs an operator/Tony push + merge to main (same
handoff pattern as prior chaba-phone dispatch branches). On-device
verify pending: phone adb was flaky last sessions; APK is staged at
`~/chaba-phone-vad/app/build/outputs/apk/debug/app-debug.apk` on omen.

## What changed (chaba-phone repo)

- `app/src/main/java/dev/chaba/phone/agent/MicVad.kt` (new) —
  `MicVadGate` state machine (IDLE→trigger→ACTIVE→endpoint+tail,
  muted()) + `WebRtcClassifier` wrapping
  `com.github.gkonovalov.android-vad:webrtc:2.0.9` (~154KB AAR, JitPack —
  chosen over Silero/ONNX ~1.5MB+runtime and SpeechRecognizer which is a
  recognizer not a frame gate; ~3900x realtime per OPS-3088 benchmark).
- `VoiceSession.kt` — captureLoop routes chunks through
  `gate.process()` when mic open && !playbackActive(), else
  `gate.muted()`; gate-closed emits zero upstream frames; prefs
  `vad_enabled` (default true), `vad_preroll_ms` (300),
  `vad_endpoint_ms` (800); `playbackActive()` = assistantSpeaking ||
  audioQueue non-empty || <1.2s since last playback write (TTS-echo
  guard, stricter than old wake-feed guard which was tightened to the
  same window); metrics logged on transitions + every 30s; `vadStatus`
  surfaced to UI.
- `VoiceScreen.kt` / `ChabaHome.kt` — hint text + link-status shows VAD
  stream %.
- `app/src/test/.../MicVadGateTest.kt` — 8 JVM tests, all green.
- `settings.gradle.kts` (jitpack), `app/build.gradle.kts` (vc11/0.9.0 +
  dep, version-pinned to 2.0.9 — 2.0.10 pulls kotlin-stdlib 2.2.0 which
  the Kotlin 2.0.21 plugin rejects).

## Design notes

- Pre-roll ~300ms ring flushes on trigger (2 consecutive speech frames)
  so first phonemes survive detector latency; live chunks stream while
  ACTIVE for a continuous server-side utterance.
- Endpointing: 800ms classifier non-speech closes the gate, then a
  600ms digital-silence tail keeps any open server turn seeing silence
  so it closes (PWA contract — withholding mid-turn frames leaves Ada
  holding).
- TTS: `muted()` force-closes any active gate, drops pre-roll (may hold
  speaker echo), never invokes the classifier on playback audio, emits
  only tail zeros. Voice barge-in during TTS is therefore impossible —
  spec-mandated "mute mic path", flagged on card.
- Open input mode is now client-VAD gated too (was continuous stream to
  server VAD); `vad_enabled=false` pref is the kill-switch. Board
  request raised for Tony's veto.
- Backend contract verified (ada-voice `backend/main.py` /ws):
  withholding frames while no turn is open is safe — turn-close relies
  on trailing live audio + tail, never on a silence trickle.

## Verify evidence

- `./gradlew testDebugUnitTest` — 8/8 MicVadGateTest green.
- `JAVA_HOME=~/jdk-17.0.21.1+2 ./gradlew assembleDebug` — BUILD
  SUCCESSFUL, APK 63.5MB.
- On-device steps (quiet-room PTT ~0 upstream bytes; speech → duplex;
  TTS → gated) NOT yet run — needs phone adb; see trail doc
  `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-vad-gate.yml`.

## Follow-ups

- Push `dispatch/20261223-vad-gate` @700c6db (omen `~/chaba-phone-vad`)
  to origin/dell and merge — Tony's call.
- On-device verify once phone adb reachable.
- persona-icon-menu branch (vc10) still unmerged on dell remote;
  vc11 keeps install ordering safe either way.

spec_coverage:
  - item: "lightweight VAD during listening (PTT/wake)"
    status: done
    note: "webrtcvad 2.0.9 (~154KB); runs whenever mic path open incl. open mode — flagged on card"
  - item: "stream only on speech + ~300ms pre-roll"
    status: done
    note: "MicVadGate preroll ring 300ms (pref vad_preroll_ms) flushed on trigger"
  - item: "endpoint ~800ms trailing silence, configurable"
    status: done
    note: "pref vad_endpoint_ms=800 + 600ms silence tail"
  - item: "TTS-echo guard: mute mic path during playback"
    status: done
    note: "playbackActive() window; muted() never feeds classifier, drops pre-roll"
  - item: "metrics: vad-triggered vs raw seconds"
    status: done
    note: "counters + 30s 'vad stats' log + UI stream-% status"
  - item: "VERIFY quiet-room/speech/TTS on device"
    status: partial
    note: "build + 8/8 unit tests green; APK staged on omen; phone adb flaky — physical verify pending"

lessons:
  - "android-vad:webrtc 2.0.10 pulls kotlin-stdlib 2.2.0 — Kotlin 2.0.21 plugin crashes; pin 2.0.9 (webrtc sources identical across tags)."
  - "Server-VAD contract: withhold frames only while NO turn is open; always emit a short digital-silence tail after gating closes or an open server turn never sees end-of-speech."
  - "dispatch-guard blocks ALL git push from dispatch sessions — leave chaba-phone branches local on the build host and document push+merge as the operator handoff."
  - "playbackActive() needs assistantSpeaking + audioQueue drain + ~1.2s decay — flag-off alone leaks TTS echo into the VAD window."
