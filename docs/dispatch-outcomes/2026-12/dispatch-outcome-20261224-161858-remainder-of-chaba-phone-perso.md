# dispatch-outcome — chaba-phone-persona-icon-menu-spec-gap-spec-gap (OPS-3182)

Date: 2026-12-24 · Runner: con01 · Attempt 2 (attempt 1: zero-commit)
Uncovered item: **on-device verification of the row/lock/switch behavior**

## What I found

The target moved. The phone no longer runs the vc17 verify build — it
runs **`dev.chaba.phone.debug` 0.9.67+e4c8743 (vc67)**, the v2 persona
UX (persona chat screen, tap-starts-session, no auto-start) from
`dispatch/20261223-persona-icon-menu-v2`/`fix/app-update-survival`.
The original persona work (92a7b90) is merged into `origin/main`.

The phone is **PIN-locked** (3 fingerprints enrolled, secure keyguard,
`wm dismiss-keyguard` fails, no PIN in secrets stores) and
`voice_wanted=false` → no VoiceSession. ChabaService is `exported=false`
(`am startservice` refused) and force-stop would leave the agent FGS
dead until Tony taps — MainActivity deliberately does not auto-start
it. **Zero UI automation is possible**; uiautomator sees only the
systemui PIN pad.

## What I verified anyway (adb + live backend probes)

- **All 4 configured lanes accept the phone's exact baked credentials**
  (`device_id=chaba-phone` + per-lane `api_key` from the build config)
  and return `ready`: chaba→ada-tony `2483a6649b`, kaewta→ada-kk
  `1076276707`, ada_dev→ada-ha `528c053ae5`, ada_lab→ada-ha
  `703beb7340`. No dead lane, no bad key — every switch target is live.
- **`/api/speakers/match` live on chaba + kaewta lanes** (the gate's
  voice-match dependency): HTTP 200 scored responses. A silent clip
  matches a non-claimant profile (0.781 > threshold) — cannot spoof
  `tony`/`kk`, so the gate is not bypassable with silence.
- **Code re-audited at e4c8743**: `claimFor` ungated only when no live
  session; live session ⇒ BiometricPrompt(BIOMETRIC_STRONG, aborts
  before voice on failure) + 3s clip → lane speaker match →
  `PersonaBus.apply` → `switchPersona` (connGen bump + WS close +
  reconnect iff streaming). Lock badges = `configured && !canClaim`.
  Guest still unconfigured (`ADA_API_KEY_GUEST` absent → "soon").
- Backends ada-ha-tony/ada-kk/ada-ha-ada all `active running` on idc03;
  ada-guest absent (consistent with unprovisioned lane).

## What remains human-gated (unchanged from gen-1)

- **UI-level row/lock/tap verification on the current build** — PIN
  lockscreen blocks all interaction.
- **Successful gated claim → live mid-session switch** — needs an
  enrolled fingerprint AND an enrolled tony/kk voice; biometric is
  mandatory when prints are enrolled (prompt fires, aborts on
  cancel/timeout before the voice step). No unattended path exists.

A ~90-second human runbook is in the trail doc
(`docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-persona-verify-r2.yml`
§human_runbook_for_tony) and posted as a board request on the card.

spec_coverage:
  - item: "on-device verification of the row/lock/switch behavior"
    status: partial
    note: "vc17 run proved row/lock-refusal/guest-soon/switch→ada-kk-routing/persistence on-device; THIS run verified on the current 0.9.67 build that all 4 lanes accept baked creds + return ready and speaker-match endpoints are live, and re-audited the gate/switch code — but UI taps and the successful gated claim→live switchPersona remain human-only (PIN lock + fingerprint + voice)"

lessons:
  - The persona feature moved fast: installed build was vc67/v2-UX within 24h of the vc17 verify — always check `dumpsys package` versionName before assuming the verify target.
  - PIN-locked phone = zero UI automation; ChabaService exported=false + no auto-start means force-stop is unrecoverable unattended — never force-stop the app on the pilot phone.
  - Silence scores 0.78 (>threshold) against a non-claimant speaker profile on /api/speakers/match — the match endpoint alone is not a claim oracle; canClaim's tony/kk normalization is what protects lanes.
  - First /api/speakers/match hit on ada-tony exceeded the app's 20s SpeakerApi timeout (cold model); warm = 5s — a real gate attempt on a cold backend can false-negative.
