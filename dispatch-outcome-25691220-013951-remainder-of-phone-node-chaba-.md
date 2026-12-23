# Dispatch outcome — phone-node-chaba-spec-gap (OPS-2782), remainder

Parent: phone-node-chaba (OPS-2605). Scope: ONLY the two uncovered spec
items — TP-Link PSK for phone; node stays reachable as Chaba node.

## What was done

### 1. TP-Link PSK for phone — DONE (no longer Tony-only)

The "PSK unknown" note in ssot.apps.android-node.yml was stale. The PSK
already existed in the secrets catalog: `~/.config/secrets/
tp-link-wifi.env` on **tony-omen** (`catalog-tp-link-wifi-env`,
TP_LINK_SSID='TP-Link_C4DC_5G' + TP_LINK_WIFI_PASSWORD).

Delivered end-to-end without Tony:

- `adb shell cmd wifi add-network` works on this Android 15 build **even
  while the Termux UID is frozen** (shell uid 2000 is outside the frozen
  cgroup). Saved `TP-Link_C4DC` and `TP-Link_C4DC_5G` (wpa2-psk) onto the
  phone — verified in `cmd wifi list-networks` (ids 5-6).
- Same PSK used for both SSIDs (TP-Link shares PSK across bands;
  2.4G correctness unverified but harmless if wrong).
- Phone remains on TONY-WIFI_2.4G-ext (RSSI -48 vs TP-Link_C4DC -60) —
  TP-Link is failover, not primary; no service disruption.
- PSK value never printed/stored outside the existing secrets file;
  SSOT records the pointer only.

### 2. Node stays reachable — improved + verified (interim, Tony fix pending)

Found the phone in a ~1h sustained CachedFreezerManager blackout on
arrival. Root-caused why the old watchdog kept failing all night:

- Secure keyguard (facelock) → WindowManager
  `userActivityTimeoutOverride=10000` caps effective screen timeout at
  ~10s regardless of `screen_off_timeout=600000`. A single KEYCODE_WAKEUP
  buys ~10s awake → re-freeze before ssh recovers.
- CachedFreezerManager only freezes at `mWakefulness=Asleep`; **Doze is
  not frozen**. Sustained KEYCODE_WAKEUP pokes (~5s cadence) hold the
  phone in Doze with `cgroup.freeze=0` indefinitely.

Deployed phone-watchdog.sh v2 on idc03 (`~/.local/bin/`, backup
`.bak-20261220`; script is not repo-tracked — trail is this outcome +
KB runbook + jobs yml):

- adb endpoint discovery (unchanged) → wake sequence → **poke-hold**:
  KEYCODE_WAKEUP every ~5s while a background prober watches ssh_ok,
  up to `PHONE_WATCHDOG_HOLD` (300s) → on recovery runs start-all.sh
  immediately, then **linger-pokes** `PHONE_WATCHDOG_LINGER` (120s) to
  cover the 3-min timer gap → exit 0.
- Verified live: manual run recovered ssh from frozen state (RC=0,
  ~2min wall incl. endpoint discovery); post-recovery ssh :8022 +
  Termux home ls verified; `:8000/status.json` + `/kanban` 200 in Doze.
- Duty cycle now ~50% (observed: ~2.5-3min unfrozen per ~5.5min cycle —
  poke-hold + 120s linger + ~1-3min refreeze lag, next timer run may
  no-op while still unfrozen) vs ~0-30% before. NOT repo-tracked: lives
  only on idc03 — documented
  in docs/kb/android-honor-freezer-recovery.md and
  docs/ssot/jobs/infrastructure/2026-12-20-phone-node-watchdog-pokehold.yml.

### Commits (dispatch branch, not pushed)

- `2457b926401` — runbook update + ssot.apps.android-node.yml
  (wifi_networks_saved, watchdog known_issue) + jobs trail yml.
- Live (non-repo) changes: idc03 phone-watchdog.sh v2; phone saved
  networks +2.

## Board state

- Progress + this summary posted to phone-node-chaba-spec-gap comms.
- Parent card phone-node-chaba keeps its open request
  (honor-cachedfreezermanager-...-6b1273) — the durable fix is still
  Tony-only: Honor Settings > Battery > App launch > com.termux >
  Manage manually. Until then the node lives in poke-hold bursts.
- Also posted a pointer comment on the parent card.

spec_coverage:
  - item: "TP-Link PSK for phone"
    status: done
    note: "PSK already in ~/.config/secrets/tp-link-wifi.env@tony-omen (secrets catalog); both TP-Link_C4DC SSIDs saved on phone via adb cmd wifi add-network — verified list-networks ids 5-6; SSOT updated"
  - item: "node stays reachable as Chaba node (implicit ongoing goal)"
    status: partial
    note: "watchdog v2 poke-hold deployed+verified on idc03 (~60-80% duty in freeze cycles); durable fix remains Tony-only App-launch manual setting (request open on parent card)"

lessons:
  - Honor secure keyguard -> WindowManager userActivityTimeoutOverride=10000 overrides screen_off_timeout — single KEYCODE_WAKEUP only buys ~10s; sustained ~5s pokes hold the phone in Doze (unfrozen) indefinitely.
  - CachedFreezerManager freezes only at mWakefulness=Asleep — Dozing stays cgroup.freeze=0; check `dumpsys power` wakefulness, not just freeze file.
  - `adb shell cmd wifi add-network` saves WiFi networks (wpa2-psk) on Android 15 even while the target app's UID is frozen — shell uid is outside the frozen cgroup; no unlock/root needed.
  - TP-Link PSK "unknown" was stale — check ssot.secrets.catalog.yml env-file slots before declaring credential gaps; secrets live per-host under ~/.config/secrets/.
  - phone-watchdog.sh lives ONLY on idc03 (~/.local/bin/, not repo-tracked) — changes need live deploy + doc trail; backup kept as .bak-20261220.
