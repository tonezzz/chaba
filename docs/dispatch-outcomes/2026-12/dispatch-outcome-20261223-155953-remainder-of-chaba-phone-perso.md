# dispatch-outcome — chaba-phone-persona-icon-menu-spec-gap

REMAINDER of chaba-phone-persona-icon-menu — uncovered item: **on-device
verification of the row/lock/switch behavior**. Executed against the
Honor phone (chaba-phone) using a verify build on tony-omen.

## What was done

1. **Verify build** — worktree `/home/tony/chaba-phone-verify` on omen,
   branch `verify/persona-on-main` @ `8b17efe`: `origin/main` (c532d69)
   + `dispatch/20261223-persona-icon-menu` merged, vc17/0.9.1. Three
   conflicts resolved (Personas.kt multipath+claims union, ChabaHome.kt
   branch side, build.gradle.kts version). LOCAL ONLY — dispatch-guard
   blocks push; branch is omen-local.
2. **Built + installed** — `assembleDebug` OK, `adb install -r` to
   100.92.65.6 succeeded ~16:10 +07.
3. **On-device verification** — uiautomator dumps + logcat + backend
   journals (full evidence in
   `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-persona-verify.yml`):
   - Row renders: Chaba/Kaewta/Guest/Triage, lock badges on restricted
     lanes, Guest "soon", top-bar active badge.
   - Lock enforced live: taps on Kaewta, Chaba, Ada Dev each raised the
     biometric gate; on cancel each refused with "can't claim X — voice
     didn't match an allowed member; staying on Ada Dev".
   - Guest: "lane isn't provisioned yet (no API key baked in)".
   - Switch→routing proven end-to-end: persisted persona=kaewta →
     service restart → WS session 020b0daff5 landed on **ada-kk**
     (:8007) — google-kk tasks returned (KK scope), kanban refused
     (lane tool perms), speaker-id enabled.
   - Persistence: pref survived restarts; PersonaBus.apply is the single
     write path.
4. **Incident + recovery** — ~16:19–16:39 phone flapped dark (wifi down,
   adb TLS dead). Recovered 16:39; new adb TLS port 41165 found by port
   scan, watchdog EPFILE updated (watchdog v3.12 rediscovered it). Root
   trigger was my earlier `svc wifi disable` probe during exploration —
   lesson below.
5. **Cleanup** — restore loop killed, phone returned to pre-session
   state: dcim-fix2 vc16/0.7.8 reinstalled via `install -r -d` (data
   preserved) because vc17 lacks the still-unmerged
   dcim-immich-sync branch. Verify APK preserved on omen.

## Result

Row/lock/switch behavior verified on-device. One sub-path remains
human-gated: a **successful** gated claim (fingerprint or enrolled
tony/kk voice) — every configured lane has non-empty claimants, so no
claim can complete unattended; the mid-session `switchPersona` WS
reconnect is code-verified but was never exercised live (all live
claims refused before apply). Also noted: `claimFor` applies the pref
without a gate when the service is stopped (by design — deferred to the
start gate, which asserts but does not re-route), so lane confinement
is a client-side UX gate; the baked per-lane API key is the real auth
boundary.

## How to verify / finish the last step

Merge `dispatch/20261223-persona-icon-menu` (or sideload the preserved
APK `omen:~/chaba-phone-verify/app/build/outputs/apk/debug/app-debug.apk`),
then on the phone with voice running: tap Kaewta → pass fingerprint →
speak → expect "verified <speaker> — switched to Kaewta", top-bar badge
change, and a new WS session on ada-kk in `journalctl --user -u ada-kk`.

spec_coverage:
  - item: "on-device verification of the row/lock/switch behavior"
    status: partial
    note: "row render + lock refusal + guest-soon + switch→lane routing (ada-kk session, KK-scoped tools) + pref persistence all verified live on-device; successful gated claim→mid-session switchPersona needs an enrolled tony/kk fingerprint or voice — impossible unattended, ~30s human step remains"

lessons:
  - Never run `svc wifi disable` (or any radio toggle) on the pilot phone during exploration — it caused a ~20min dark window; recovery needed port re-discovery.
  - adb wireless-debugging TLS port rotates (39493→41165); when `adb connect` refuses, parallel nc-scan 32768-60999 finds the new port in ~1min, then update phone-watchdog.adb-endpoint.
  - Honor/MagicOS freezes background apps hard — Termux ssh + phoneapp survive via watchdog pokes, but adb TLS and tailnet flap during doze; check mWakefulness before long adb sessions.
  - Persona claim gate is client-side only: service-stopped persona requests apply the pref ungated and the start gate only asserts identity (no lane re-check); per-lane API key is the real boundary.
  - `adb install -r` refuses version downgrades — use `install -r -d` to restore an older build without wiping app data.
