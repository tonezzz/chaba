# Dispatch outcome — chaba-phone-persona-icon-menu (OPS-3126)

Date: 2026-12-23 · Runner: con01 · Card: `chaba-phone-persona-icon-menu`
Repo: `tonezzz/chaba-phone` — clone `/home/tony/chaba-phone-persona` on
tony-omen, branch **`dispatch/20261223-persona-icon-menu`**, commit
**`92a7b90`**, **pushed to `dell` remote** (new ref — merge to main is
Tony's call, same as prior chaba-phone dispatch branches).
v0.8.0 / versionCode 10 (sibling session took vc9/0.7.1 mid-flight).

## What changed

One-tap persona icon row on the Chaba App home screen — no sub-page
navigation. 7 files, +380/−40:

- **`Personas.kt`** — `Persona.GUEST` (ada-guest lane, renders "soon"
  until `ADA_API_KEY_GUEST` is baked), per-persona `claimants` +
  `homeRow` flags, `restBase` for per-lane REST calls,
  `PersonaBus.apply()` as the single write path: persists the pref AND
  pushes into the live service (`ChabaService.setPersona` reconnects
  the WS — mid-session switch = end session + reconnect with the new
  lane's endpoint+key, the spec's "simplest correct v1").
- **`ChabaHome.kt`** — `PersonaRow` composable above the module grid:
  one tap per persona, active lane highlighted + named in the top bar
  (`personaBadge`), lock badge on lanes the verified identity can't
  claim, gate/claim status line under the row.
- **`IdentityGate.kt`** — `verifiedSpeaker` state fed by the voice
  match only (`owner_asserted` deliberately excluded — it elevates to
  the key-pinned owner, not a claimable identity), 10-min freshness
  TTL, `canClaim()`/`claimFor()`; restricted lanes run the
  biometric+voice gate on demand. Claim model: **tony unlocks all
  lanes; kk claims member lanes; guest open to any verified speaker**
  once provisioned.
- **`SpeakerApi.kt`** — lane-aware `/api/speakers/match`: queries the
  TARGET lane's speaker store first, falls back to the tony lane.
- **`MainActivity.kt` / `build.gradle.kts` / `README.md`** — gate
  wiring, `ADA_API_KEY_GUEST` plumbing + vc10/0.8.0, docs.

## Key finding — backend needs nothing new for tony/kk

Verified in ada-voice: **there is no persona param on the voice WS
wire — routing IS the endpoint+key pair.** CHABA→`ada-tony:8002`,
KAELWTA→`ada-kk:8007` (enum misspelled `KAELWTA`), ADA_DEV→omen:8005.
Each backend owns its banks/CMS/tool profile, so Kaewta structurally
cannot see Tony banks and tool permissions are per-lane already.
`speaker_id` expectations ride the per-lane key + `device_id`. The
spec's "verify exact param name" resolves to: none exists; the app
selects the lane by connecting to its endpoint with its key.

The **guest lane is the only backend gap** — `ada-guest.service`
(`CHABA_MEMORY=1`, file-backed public memory) is planned per
`docs/kb/chaba-guest-service.md` but not provisioned. Carded:
**`ada-guest-lane-provision-guest-chaba-bac-8ebc3d`** (ADA-3133,
queued, spec_verified stamped) — service + env + keys + cgroup caps +
`ADA_API_KEY_GUEST` mint; flips the Guest tile live on rebuild.

## Verified / not verified

- `./gradlew assembleDebug` on con01: **BUILD SUCCESSFUL** (JDK17,
  secrets in `~/.gradle/gradle.properties`). APK ~63 MB staged at
  `/tmp/chaba-phone-v080.apk`, copied to idc03.
- **On-device install NOT completed**: `adb install -r` to
  `100.92.65.6:39493` timed out (120 s), follow-up `adb shell echo OK`
  also timed out — phone adbd accepts TCP but doesn't answer; dozing /
  FBE-locked (same failure mode as prior sessions). Needs physical
  wake/unlock, then install + verify: row renders, tap switches lane
  (logcat shows WS reconnect to new URL), lock badges, guest "soon".

## Coordination notes

- Read OPS-0061/OPS-0075 context + lane SSOT before hands-on; claimed
  on the card at 10:32.
- **Concurrent-session collision handled**: the mn01 dispatch landed
  persona tiles (`f794044`, `ChabaModule.personaId`), the
  `MY_PACKAGE_REPLACED` receiver, and v0.7.1/vc9 on dell/main while
  this session worked. Rebased onto `1d26552`, resolved the
  versionCode conflict to vc10/0.8.0 — the two features compose
  (tiles on the grid + icon row above it).
- Pushed only the `dispatch/*` branch to the `dell` remote — no push
  to `main`, no deploy, per dispatch rules.

## spec_coverage

```yaml
spec_coverage:
  - item: "persona icon row/menu — tap once to select active persona, no sub-page navigation"
    status: done
    note: "PersonaRow composable on ChabaHome above module grid; one tap selects; commit 92a7b90 on dispatch/20261223-persona-icon-menu (dell remote)"
  - item: "switch applies to voice WS session params / speaker_id / memory-bank scope / tool permissions"
    status: done
    note: "verified no persona param exists — endpoint+key IS routing; per-lane backends own banks/tools so Kaewta cannot see Tony banks; SpeakerApi.match made lane-aware"
  - item: "persist selection; show active persona clearly"
    status: done
    note: "PersonaBus.apply persists pref + live reconnect; top-bar personaBadge + row highlight"
  - item: "switching mid-session = end WS session and reconnect with new params"
    status: done
    note: "ChabaService.setPersona via PersonaBus.apply — single write path"
  - item: "biometric identity gate constrains which personas a finger/voice can claim"
    status: done
    note: "canClaim/claimFor + 10-min voice-match TTL; tony=all, kk=member lanes; owner_asserted excluded deliberately"
  - item: "backend: verify ada-voice per-session persona routing; card backend half if needed"
    status: done
    note: "verified 3 lanes live, routing=endpoint+key; guest lane carded ADA-3133 (queued, spec_verified)"
  - item: "on-device verification of the row/lock/switch behavior"
    status: partial
    note: "build-verified + APK staged; adb install blocked — phone adbd dark (doze/FBE), needs physical wake"
```

## Follow-ups

- Merge `dispatch/20261223-persona-icon-menu` → main on
  `tonezzz/chaba-phone` (on `dell` remote).
- Wake/unlock the Honor phone, install vc10, verify row + lane switch +
  lock badges live.
- ADA-3133 provisions ada-guest; once `ADA_API_KEY_GUEST` lands in omen
  `~/.gradle/gradle.properties`, rebuild flips the Guest tile from
  "soon" to live.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-persona-icon-row.yml`

## lessons

- Kotlin KDoc block comments NEST — a `/api/*` glob inside `/** ... */`
  opens an unclosed comment and breaks compile; avoid `/*` sequences in
  doc text.
- chaba-phone lane routing has no wire param — endpoint+key pair is the
  persona; "verify the param name" questions resolve to checking
  Personas.kt + ssot.apps.ada-persona-lanes.yml, not ada-voice.
- Phone adb (`100.92.65.6:39493`) can accept TCP while shell/install
  time out — doze/FBE; probe with a short `echo OK` before a 120 s
  install attempt.
- Sibling dispatches land chaba-phone work on dell/main mid-session —
  always rebase the dispatch branch and bump versionCode past whatever
  just merged (vc9 was taken while this ran → vc10).
- `git push dell dispatch/<branch>` from the omen clone works for
  chaba-phone handoff (new ref, non-bare remote accepts non-HEAD
  branches) — no GitHub auth needed on omen.
