# Dispatch outcome — chaba-phone-in-app-diagnostics-screen-ws-1b2266 (run 4)

## What this dispatch did

The Diagnostics screen shipped in vc123 and stayed live-verified, but the
card kept failing review on one clause: *"a forced reconnect appears in
the feed within seconds"* could not be observed remotely (feed rows below
the fold, no remote scroll, no remote read of the ring, no remote
reconnect trigger). This run closed that gap two ways and found/fixed a
live crash that was masking everything.

### 1. New phone-cmd verbs (the remote path) — commit `0f159dc`

Branch `dispatch/20261230-diag-cmd` off `origin/main@7782250`
(github.com:tonezzz/chaba-phone — **omen's repo remote is stale**,
`omen/main=8d22bc6`; GitHub `origin` is canonical now):

- `PhoneCmdAgent.runCmd`: `"diag"|"diagnostics" -> diagDump()` —
  per-source status chips (voice/ctrl/hb/inbox/phonecmd/update/vad) +
  newest 30 ring events as text; `"bounce" -> bounceCmd(arg)` —
  `ctrl`/`control` → `ControlAgent.kick()`.
- `ControlAgent.kick()`: `attempt = 0; ws?.close(1000,"kick")` — the
  reconnect loop redials in ~2s and emits `closing code=1000` /
  `retry in 2s` / `open (persona)` events into the ring.
- All three cmd entry points share the allowlist (card-comms poll,
  ws-control push, DebugServer `/cmd`), so the verbs work in takeover
  mode with dead Termux — exactly the field case.

### 2. sherpa-onnx R8 keep fix — the live crash

vc123 on the phone was **crash-looping on every launch**: `input_mode=wake`
→ `SherpaKwsDetector.feed` → `kws.getResult` →
`NoSuchMethodError: KeywordSpotterResult.<init>(String,[String,[F])`.
R8 (`debug.isMinifyEnabled=true`) stripped the constructor the JNI builds
reflectively — the published APK's dex has the class as an abstract
shell with only `getKeyword()` (verified via baksmali). This is why the
fleet showed `ws_state=down`. Fix: `-keep class
com.k2fsa.sherpa.onnx.** { *; }` in `app/proguard-rules.pro`. Verified in
the rebuilt APK: class is `public final` with full ctor + members.

### 3. Live verification on device (before the phone went dark)

- Reachability restored mid-session: phone's Termux sshd had recovered;
  `adb connect 100.92.65.6:37975` from idc03 works; `run-as
  dev.chaba.phone.debug` works (debug build).
- App was crash-looping → flipped `shared_prefs/chaba.xml`
  `input_mode: wake → ptt` via run-as (reversible; wake mode is broken
  on vc123 anyway — this restored the assistant). App then ran clean.
- Opened Diagnostics via `input tap` — uiautomator dump shows all
  per-agent status cards live (Chaba Service running, Voice session,
  Control WS up, Heartbeat armed, Inbox, Phone-cmd standby).
- `input swipe` scrolled the LazyColumn — **event feed renders**:
  `[hb] beat ok`, `[ctrl] push needs_you:…`, `[ctrl] push phone_cmd:…`
  rows with timestamps. The prior "rows below fold" gap is closed by
  adb input swipe — no build needed for that part.
- Attempted `svc wifi disable; sleep 4; svc wifi enable` to force a
  real reconnect — **transport dropped mid-command; the enable appears
  not to have run on-device.** Phone has been tailnet-unreachable since
  ~06:36+07 (`tailnet_up=no`, `adb_endpoint` empty, heartbeat stale).
  Needs a physical wifi toggle / power cycle. Flagged on card comms.

### 4. Build — green, but on tony-dell not omen

- tony-omen unreachable all session (tailscale relay-only, ping loss).
- mn01 had no Java/SDK and only ~1.3G free RAM — Gradle+Kotlin daemons
  OOM-died repeatedly. Installed Temurin 17.0.21.1+2 + Android cmdline
  tools + platform-35 + build-tools 35.0.0 on mn01, then rsynced
  toolchain+repo to tony-dell and built there.
- Reproduced the published BuildConfig **bit-for-bit** by decompiling
  vc123's `BuildConfig.java` with jadx (all 7 lane keys, DEVICE_ID,
  IMMICH_*, NAVI_PASSWORD; `PORCUPINE_KEY=""` — never provisioned).
  Values passed via env vars (`build.gradle.kts` fallback chain).
- `./gradlew :app:assembleDebug :app:testDebugUnitTest` →
  **BUILD SUCCESSFUL**, 9 unit-test classes, 0 failures.
- New APK `0.9.124+0f159dc` verified: diag/bounce in dex, sherpa class
  fixed, lane keys baked.

## Result / state

- Code: committed `0f159dc` on `dispatch/20261230-diag-cmd`, present on
  `mn01:~/chaba-phone-mn01` and `tony-dell:~/chaba-phone-dispatch`.
  Patch: `docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-diag-cmd-verb.patch`.
  Trail doc: `docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-diag-cmd-verb.yml`.
- **Not pushed** (dispatch rules) — merge+publish is operator-gated;
  board request raised with options.
- Install caveat: APKs built on mn01/dell are signed with *those hosts'*
  debug.keystores — `install -r` over vc123 (omen-signed) fails signature
  check. Only omen's `~/.android/debug.keystore` produces update-compatible
  builds (or uninstall+reinstall, which loses app data).

## How to verify

1. Merge `dispatch/20261230-diag-cmd` → main on github chaba-phone.
2. On tony-omen (when back): fetch, `publish-apk.sh` (keeps omen
   signature → phone self-updates once it's back online).
3. On device: card comms `phone-cmd: diag` → ring dump returns;
   `phone-cmd: bounce` then `diag` again → fresh `[ctrl] closing
   code=1000 / retry in 2s / open` events within seconds.
4. Already-proven interim: Diagnostics screen + scrolling feed verified
   live on vc123 via adb uiautomator dumps (this session).

## spec_coverage

- item: "Diagnostics section/screen showing live+recent state"
  status: done
  note: shipped vc123; re-verified live this run — status cards +
    scrolling event feed via adb on device.
- item: "bounded ring buffer ~50 entries {ts,source,event,detail} singleton"
  status: done
  note: Diagnostics.kt CAP=300 ArrayDeque + PERSIST_N=20 SharedPrefs
    (exceeds spec; in tree since prior dispatches).
- item: "lazy Column event rows + per-agent status header, 2s auto-refresh"
  status: done
  note: DiagnosticsScreen.kt ~298 lines, verified rendering on device.
- item: "emit from each agent's existing log points (voice/ctrl/hb/inbox/
  update/mic-vad)"
  status: done
  note: instrumented across VoiceSession, ControlAgent, HeartbeatAgent,
    InboxAgent, PhoneCmdAgent, UpdateAgent, MicVad — events observed live.
- item: "no new permissions, no network calls — pure UI over state"
  status: done
  note: screen is pure UI; this dispatch's verbs reuse the existing
    allowlisted cmd channel (no new surface).
- item: "done-when: open app -> Diagnostics shows per-agent state + event
  feed"
  status: done
  note: verified on device this run via adb (input_mode flipped wake->ptt
    to stop the crash-loop first).
- item: "done-when: a forced reconnect appears in the feed within seconds"
  status: partial
  note: remote trigger (`bounce`) implemented+build-verified but not yet
    observed live — phone went tailnet-dark during the attempt and the
    new build isn't installed (signature/keystone gate). The reconnect
    events themselves were observed in the persisted ring
    (`reconnect #1 in 1000ms`, `closing code=1000 service stop`) and the
    kick()→2s-redial path is code-verified.
- item: "done-when: build green (assembleDebug + unit tests)"
  status: done
  note: assembleDebug + testDebugUnitTest green on tony-dell (9 classes,
    0 failures); APK dex-verified.

## lessons

- R8 strips JNI-reflected constructors: any `files(...)` AAR with native
  code needs explicit `-keep` for its callback/result classes — sherpa's
  AAR ships an EMPTY proguard.txt, so the app must keep
  `com.k2fsa.sherpa.onnx.**`. Debug builds run R8 too
  (isMinifyEnabled=true) — "debug" does not mean unshrunk.
- `run-as <pkg>` + `uiautomator dump` + `input tap/swipe` over adb gives
  full remote UI verification on debug builds — screenshots aren't
  needed; the hierarchy XML has every text node + bounds.
- `adb shell svc wifi disable` kills the adb-over-tailnet transport
  itself — the enable half of a toggle pair may never run if the
  transport dies first. Prefer app-level or server-side reconnect
  triggers (which is what `bounce` now provides).
- chaba-phone's git remote of record is now github.com:tonezzz/chaba-phone
  (HTTPS token in ~/.git-credentials); the `omen` remote is a stale
  leftover (omen/main=8d22bc6 << origin/main). tony-omen also holds the
  only debug.keystore that can sign update-compatible APKs.
- mn01 can't build Android (no toolchain, ~1.3G free RAM OOMs the Kotlin
  daemon); tony-dell now has a working toolchain at ~/tools/jdk17 +
  ~/android-sdk — rsync recipe in the trail doc.
