# Dispatch outcome — honor-phone-native-app-spec-gap remainder (item 6: WAKE-WORD)

Date: 2026-12-23 · Worktree: `dispatch/20261223-000015-remainder-of-honor-phone-nativ` (idc02)
Card: `honor-phone-native-app-spec-gap-spec-gap` — uncovered item 6 only.

## What this session did

Delivered spec item 6 (WAKE-WORD phase 2) in the **chaba-phone** repo
(`tonezzz/chaba-phone`), branch **`dispatch/20261223-wake-word-porcupine`**
(commit `901ea78`, based on the unmerged `dispatch/v040-identity-location-ptt`
`d36b429` — merge order: v040 first, then this). v0.5.0 / versionCode 6.

### Porcupine wake-word — real implementation, not scaffold

- `app/build.gradle.kts`: `ai.picovoice:porcupine-android:3.0.1`
  (Maven Central, published 2023 — well past the 7-day rule);
  `PORCUPINE_KEY` BuildConfig flag already existed.
- `agent/WakeWord.kt` rewritten: `WakeWordDetector` wraps the low-level
  `ai.picovoice.porcupine.Porcupine` API — `Builder.setAccessKey().setKeyword()
  .setSensitivity(0.5).build(context)`, `process(short[])` per engine
  `frameLength` frame. Custom `assets/porcupine/*.ppn` takes precedence;
  otherwise built-in **JARVIS** keyword (models ship inside the AAR —
  no console export needed). Detector owns engine lifecycle
  (`delete()` on close), re-chunks arbitrary PCM into exact frames,
  disables itself after 10 consecutive `PorcupineException`s.
- `VoiceSession.captureLoop`: feeds the detector REAL mic PCM every
  chunk — **skipped while `assistantSpeaking`** so Ada's TTS can't
  self-trigger the wake word (the 2026-12-22 echo-loop lesson). Lazy
  create/teardown via `syncWakeDetector()` as `inputMode` changes;
  max 3 init retries.
- `ChabaService`: `inputMode` ∈ `open|ptt|wake` (replaces the v0.4.0
  `pttMode` bool; `loadInputMode()` migrates the `ptt_mode` pref).
  Wake open-window: detection arms 15 s; `noteUserActivity()` (called
  on server `speech_started`) extends +8 s and `wakeGateOpen()` extends
  +3 s while Ada speaks — rolling conversation window capped at 60 s
  per wake, so barge-in and follow-ups aren't truncated. Hold-to-talk
  remains a manual override in both gated modes.
- UI: Voice screen gets a three-chip **Mic mode** selector
  (Open mic / Push-to-talk / Wake word) with per-mode hint text;
  hold-to-talk surface shows in both gated modes; Tools → Wake word
  reports armed/disabled + live mode. README documents the whole flow.

### The spec's "or" — both branches delivered

- **Server-side VAD**: already live (continuous 16 kHz stream); now an
  explicit named mode ("Open mic") instead of an implicit default.
- **Porcupine**: code-complete end to end. The only remaining step is
  provisioning `PORCUPINE_KEY` — a free Picovoice Console AccessKey
  only Tony can create (decision card
  `chaba-phone-porcupine-wake-word-decision`, still open). Same
  build-time-secret model as `ADA_API_KEY`. Optional custom "chaba"
  .ppn drops into `assets/porcupine/` later — no code change needed.

## Verified

- `assembleDebug` on tony-omen (JDK17 + Android SDK): **BUILD
  SUCCESSFUL**, `app-debug.apk` vc6 produced (63 MB — Porcupine native
  libs for all ABIs).
- Compile-level verification only for the new code — two errors found
  and fixed (private `WakeWord.TAG`, dropped `Switch` import).
- **Phone is tailnet-offline** (FBE unlock gate, open request on the
  parent card since 2026-12-22 ~23:40) — no install/on-device run
  possible this session. First wake-word test needs: phone powered +
  unlocked, `PORCUPINE_KEY` in omen `~/.gradle/gradle.properties`,
  rebuild, install via idc03 adb.

## spec_coverage

```yaml
spec_coverage:
  - item: "6. WAKE-WORD (phase 2): push-to-talk first, then Porcupine or server VAD"
    status: done
    note: "PTT shipped v0.4.0 (verified on-device earlier). Server-VAD branch live + now explicit 'Open mic' mode. Porcupine branch code-complete on dispatch/20261223-wake-word-porcupine (901ea78): vendored SDK, real detector on capture path, 3-mode UI, build-verified on omen. Runtime activation awaits PORCUPINE_KEY (decision card chaba-phone-porcupine-wake-word-decision) + phone unlock — credential/physical gate, not engineering scope."
```

## Follow-ups

- Merge order on `tonezzz/chaba-phone`: `dispatch/v040-identity-location-ptt`
  → `dispatch/20261223-wake-word-porcupine` → main (Tony's call, as before).
- Tony: pick Porcupine-vs-server-VAD on
  `chaba-phone-porcupine-wake-word-decision`; if Porcupine, create the
  free AccessKey, add `PORCUPINE_KEY` to omen gradle.properties, rebuild.
- Power on + unlock chaba-phone (still dark since the FBE-gated reboot),
  then install vc6+ and test: mode chips render, wake mode without key
  degrades to hold-to-talk, with key say "Jarvis".

## lessons

- `rsync -az` of a file list with `--relative` into a remote dir nests
  the full source path — created stray `app/src/...` duplicates that
  broke the Kotlin compile. Sync whole trees or use `-R` carefully.
- `rsync --delete` to omen's build tree wiped gitignored
  `local.properties` (sdk.dir) — restore it after any tree sync.
- Picovoice Porcupine Android ships built-in keyword models inside the
  AAR (JARVIS/COMPUTER/etc.) — only the AccessKey is needed; custom
  "chaba" .ppn is optional console work, not a blocker.
- Feeding a wake-word detector from an existing AudioRecord loop beats
  PorcupineManager (which wants its own recorder): same 16 kHz PCM16,
  just re-chunk to `frameLength`; skip frames while TTS plays.
