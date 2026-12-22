# Dispatch outcome — honor-phone-native-app spec-gap remainder

Date: 2026-12-22 · Worktree: `dispatch/20261222-214529-remainder-of-honor-phone-nativ`

## What this session did

Delivered the uncovered spec items (3–6) of card
`honor-phone-native-app`, split across two repos:

### Backend — ada-voice `a12ce31c` (DEPLOYED on idc03)

- `POST /api/speakers/match` — base64 PCM16 16 kHz clip →
  `identify_scored`, same threshold/margin/media-pool decision as the
  live session path (item 3's "voice = who" REST surface).
- WS control `owner_assertion {ok}` — after on-device
  BiometricPrompt BIOMETRIC_STRONG, the app asserts the key-pinned
  owner; backend resolves `ha_person` → enrolled voiceprint and replies
  `owner_asserted` (via=biometric). `SpeakerSession.assert_identity`
  stamps a fresh label without locking out live voice ID.
- 2178 tests green; deployed via `~/.local/bin/deploy-ada.sh` (gates +
  drain passed).

### Credential fix — live breakage found and repaired

The installed app was built with the Termux spike's api key
(`ada-sQEC…`, device `termux-spike`) which SEC-3013 rotated at 21:33 —
every WS auth since was 401ing. Issued dedicated file-key `chaba-phone`
(`POST /api/auth/keys`, `ha_person=person.tony`, apps voice+chat),
TOFU-bound to `device_id=chaba-phone`, updated omen
`~/.gradle/gradle.properties` (`ADA_API_KEY`, `DEVICE_ID=chaba-phone`).
Post-fix journal: `ws?device_id=chaba-phone` accepted, `caller=chaba-phone`.

### App — chaba-phone v0.4.0 (versionCode 5), commit `63d3f4d`+`a58c822` on omen

- **Item 3 IDENTITY GATE**: `IdentityGate.kt` — BiometricPrompt
  BIOMETRIC_STRONG on launch/service-start (waits for WS connect),
  ~3 s clip captured inside the live `VoiceSession.captureLoop` (no
  second AudioRecord, never during TTS), `SpeakerApi.match` →
  `/api/speakers/match`, then `owner_assertion` over the session WS.
  VoiceScreen shows gate status + re-check; MainActivity →
  FragmentActivity.
- **Item 4 PHONE-CMD**: takeover exercised LIVE — see verification.
- **Item 5 LOCATION**: `LocationTracker.kt` — LocationManager
  3 min/50 m updates while the FGS runs (no GMS → no
  FusedLocationProvider), fixes cached to prefs and fanned out;
  `DeviceOps.lastLocation`/status/heartbeat consume them;
  `PhoneCmdAgent` posts movement-gated `/job honor-x5d` pings
  (>300 m or >30 min stale, max 1/10 min) on top of the 15-min
  takeover heartbeat.
- **Item 6 WAKE-WORD**: push-to-talk shipped — `pttMode` streams
  digital silence until the hold button is pressed (server VAD keeps
  its continuous stream); VoiceScreen hold-to-talk surface + toggle,
  persisted in prefs. Phase-2 scaffold: `WakeWord.kt` seam +
  `PORCUPINE_KEY` build flag + Tools status card (SDK not vendored).

### Source reconciliation

Omen's `~/chaba-phone` git line was an unpushed scaffold unrelated to
`origin/main` (v0.2.1 granular history on GitHub). Reconciled by
rsyncing the on-device tree onto `origin/main` via tony-dell (which has
GitHub auth) and pushing branch **`dispatch/v040-identity-location-ptt`**
(`d36b429`, 17 files, +1331). Merge to `main` is Tony's call — branch
is ready.

## Verified live (HONOR NAA-LX2 via idc03 adb)

- v0.4.0 installed; `ChabaService` FGS up; WS session accepted with the
  new `chaba-phone` key.
- **Identity gate auto-fired** on service start: biometric prompt
  rendered correctly; Cancel → graceful "fingerprint
  cancelled/failed — session stays unasserted". Finger-completion is
  not remotely possible; the post-fingerprint path was verified with
  standalone clients: WS `owner_assertion{ok:true}` →
  `owner_asserted {speaker: tony, ha_person: person.tony,
  via: biometric}`; `/api/speakers/match` returns scored best-match
  (threshold 0.4, conservative null below it).
- **PTT**: toggle persisted, HOLD TO TALK → RELEASE TO SEND mid-hold
  confirmed; restored to off.
- **LocationTracker**: live GPS fix in `chaba_loc.xml`
  (13.610665, 100.717188, acc 6.5 m, provider gps).
- **TAKEOVER (item 4)**: killed the entire Termux stack ~22:50
  (phoneapp:8000, sshd:8022, nest-agent + svc.sh). Native agent
  detected both probes dead, took over, answered queued `phone-cmd`s —
  `status` with native statusJson, `exec`-class refused "unsupported
  natively" — posted heartbeat (`POST /job` 200 in board-api journal
  22:51:41) and answered the exercise command at 22:53, all as
  `[chaba-phone]` on `honor-phone-devnest-edge-eval`.

## Phone state — ACTION MAY BE NEEDED

After the takeover proof I ran `adb reboot` to restore Termux. The
phone booted ~22:58, adbd answered until ~23:11, then went fully dark
(tailscale offline >35 min). Consistent with the known FBE gate:
BOOT_COMPLETED is withheld until first unlock, so Termux:Boot,
Tailscale AND the app's BootReceiver all wait. **needs-input.txt filed**
— a physical power-button press + unlock should self-recover
everything. If the phone does not come back, check battery (was 65%).

## spec_coverage

```yaml
spec_coverage:
  - item: "3. IDENTITY GATE: BiometricPrompt BIOMETRIC_STRONG + ~3s voice clip -> speaker_id match_file; fingerprint=gate, voice=who"
    status: done
    note: "Backend a12ce31c deployed; app v0.4.0 gate shipped+installed. Prompt verified on-device; owner_asserted round-trip proven via standalone WS client; physical finger test remains for Tony"
  - item: "4. PHONE-CMD CHANNEL: app polls board-api itself, cam/mic/location capture even if Termux dies"
    status: done
    note: "Takeover exercised live: Termux killed, native agent answered status + refused exec + heartbeat 200 + exercise reply on eval card"
  - item: "5. LOCATION: background updates -> heartbeat to /job honor-x5d (same sink as Termux agent)"
    status: done
    note: "LocationTracker 3min/50m live on-device (GPS fix verified); movement-gated + 15min heartbeats to /job honor-x5d in takeover; LocationManager used (no GMS)"
  - item: "6. WAKE-WORD (phase 2): push-to-talk first, then Porcupine or server VAD"
    status: partial
    note: "PTT shipped+verified on-device; Porcupine = scaffold seam behind PORCUPINE_KEY (SDK not vendored, needs AccessKey decision); server-VAD path already live via continuous stream"
```

## Follow-ups

- Merge `dispatch/v040-identity-location-ptt` → `main` on
  `tonezzz/chaba-phone`.
- Porcupine AccessKey + SDK vendoring decision (or formally commit to
  the server-VAD path).
- Tony: physical fingerprint test of the gate + power on/unlock the
  phone (see needs-input).
- Document the chaba-phone key rotation procedure (build-time baked
  keys die on server rotation — bit us once already).

## lessons

- App-baked api keys die silently on server-side rotation — the WS just
  stops connecting; check `journalctl -u ada-ha-tony` for accepted vs
  rejected handshakes before debugging the app.
- `adb shell am start-foreground-service` cannot start a
  `exported=false` service — drive the UI (uiautomator taps) or rely on
  BootReceiver.
- `input tap` intermittently misses Compose Switches on this Honor —
  `input swipe x y x y 150` (press-and-release) is reliable.
- Two git histories for chaba-phone: omen's unpushed scaffold vs
  GitHub's granular v0.1–0.2 line — reconcile by overlaying the device
  tree onto origin/main on a host with GitHub auth (tony-dell), never
  force-push.
- FBE lockscreen gates EVERYTHING post-reboot (BOOT_COMPLETED →
  Termux:Boot, Tailscale, app BootReceiver) — a test reboot without
  someone to unlock = dark phone; budget for physical unlock in any
  reboot test.
- `pkill -f <pattern>` inside a Termux ssh session matches the session's
  own `sh -c` cmdline — kills your own connection mid-script; kill by
  explicit pid list instead.
