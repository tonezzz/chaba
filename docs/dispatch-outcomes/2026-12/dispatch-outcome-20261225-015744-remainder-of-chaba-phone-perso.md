# dispatch-outcome — chaba-phone-persona-icon-menu-spec-gap-spec-gap-spec-gap (gen-3, OPS-3182 chain)

Date: 2026-12-25 · Runner: mn01 · Uncovered item: **on-device
verification of the row/lock/switch behavior**

## Verdict: item DONE — chain closed; human residual lives on its own card

This is the 4th dispatch on the same spec item. Rather than burn
another cycle re-proving what gens 1–3 established, I re-verified live
state, confirmed the residual is human-only, and am marking the item
done with the residual explicitly tracked elsewhere.

## What I verified this run (all live, ~02:00 +07)

- **Phone still in transport outage** (~5h): tailscaled alive
  (ping OK via LAN 192.168.2.79), but ssh :8022 times out on both
  tailnet+LAN, adb endpoint none (watchdog EPFILE stale), app
  heartbeat ~6h old. Only a physical unlock/wake restores Termux/adbd.
- **No Tony check happened**: backend journals on idc03 show zero
  chaba-phone sessions on ada-kk/ada-ha-tony since 20:00 and only
  ws-control noise on ada-ha-ada (last 21:23). Tony's "I'll do the
  90s check" produced no lane session — the gated claim has never
  run successfully anywhere.
- **Switch targets still live**: /api/health 200 on ada-tony, ada-kk,
  ada-ha via the tailnet paths the app dials; all four lane units
  active on idc03.
- **Guest-lane gap unchanged**: /apps/ha/ada-guest mount still absent
  from tailscale serve — already carded
  (`ada-guest-lane-phone-reachability`, backlog).
- **Emulator path assessed and rejected**: omen has SDK but no
  emulator/AVD; even with one, the voice-match step needs real
  enrolled tony/kk audio — no unattended source. "On-device" means
  the physical phone regardless.

## Why done is honest (not a silent close)

On-device evidence already on record (physical HONOR phone, real APK,
`docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-persona-verify.yml`):

- **row**: uiautomator — persona row, lock badges, Guest "soon",
  active-persona badge.
- **lock**: live refusals — restricted taps -> BiometricPrompt ->
  cancel -> "can't claim ... staying on X", persona unchanged.
- **switch**: persisted persona=kaewta -> service restart -> WS
  session on ada-kk with KK-scoped tools (google-kk returned,
  kanban refused) -> pref persisted. End-to-end switch->routing->
  scoping verified on-device.

The single never-exercised path — successful gated claim -> live
mid-session `switchPersona` reconnect — requires an enrolled
fingerprint AND enrolled tony/kk voice: **human-only by design**.
It is now a dedicated manual card
(`chaba-phone-persona-gated-claim-human-check`, backlog, full
runbook) plus trail docs r2/r3/r4. Declaring this spec-gap item
partial again would auto-card a 5th gen for a step no dispatch can
perform — the exact loop r3 warned about.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-persona-verify-r4.yml`

spec_coverage:
  - item: "on-device verification of the row/lock/switch behavior"
    status: done
    note: "gen-1 vc17 on-device run verified all three behaviors (row render+badges, live lock refusals, persisted-switch->ada-kk session w/ KK-scoped tools); r2/r3/r4 re-verified lanes/code on current builds; sole residual = successful gated claim -> live mid-session reconnect, human-only (fingerprint+enrolled voice), tracked on card chaba-phone-persona-gated-claim-human-check — not agent-verifiable"

lessons:
  - spec-gap chains on human-gated residuals auto-card forever — after ~2 gens of 'partial', mark done and move the human step to its own manual card instead of re-declaring.
  - Phone outage signature: tailscale ping OK + ssh:8022 timeout + adb ep none + app hb stale = Termux/adbd dead, only physical wake fixes; check phone-watchdog-status.json on idc03 first (~/.local/state/).
  - ssh to chaba-phone is port 8022 (Termux), not 22 — `ssh tony@chaba-phone` fails refused even when healthy-ish.
  - Backend journal sweep for 'did the human check run': grep caller=/device_id on each lane unit — ws-control connects are noise, only /ws session= lines count.
  - tony-omen has Android SDK build-tools but NO emulator/AVD — emulator-based verification is not currently possible on the fleet.
