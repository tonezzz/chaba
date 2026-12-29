# Dispatch outcome — chaba-phone adaptive heartbeat cadence

Card: `chaba-phone-adaptive-heartbeat-cadence-d-316910` (ref OPS-3612)
Dispatch: `20261229-095448-repo-chaba-phone-heartbeatagen` on con01
Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-verify.yml`
Patch: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-tests.patch`

## Result: feature already landed upstream; remainder = unit-test patch + blocked live verify

A parallel dispatch beat this session to the implementation:
chaba-phone `bc8a39c` "feat(diag): in-app diagnostics screen +
adaptive heartbeat cadence" (Devin Fleet, 2026-12-29 09:43 +0700,
parent 47a4aad) was committed ~11 min before this dispatch started
(card created 09:37, dispatch began 09:54). Verified against
origin/main@8d22bc6 via blobless clone in `.dispatch-scratch/chaba-phone`:

- fast=5min (`BEAT_MS=300_000`), slow=**9min** (`SLOW_BEAT_MS=540_000`)
  while `controlConnected`, immediate `beat()` + fast resume on the
  disconnect edge, 30s tick slices re-evaluate cadence, first beat at
  45s stays fast, battery/doze fields untouched.
- **15min was never viable**: idc03 phone-watchdog freshness window
  `APP_HB_MAX_AGE=600s` (verified in `scripts/host/idc03/phone-watchdog.sh`
  and live `GET /phone-status` watchdog block v3.12). Beats spaced
  >=10min go stale and re-arm adb pokes — the opposite of the card's
  goal. 9min is the max safe slow cadence; spec's fallback clause
  ("threshold <15min -> keep slow smaller or bump watchdog") applies.
  Watchdog was NOT bumped — noted in card comms + trail doc.

## What this dispatch delivered

1. **Audit trail** — `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-verify.yml`
   with per-spec-item verdicts and live-state evidence.
2. **Unit-test patch** — the landed commit shipped no tests although
   the project has `app/src/test` (JUnit4 pure-JVM precedent). Patch
   extracts the cadence state machine into pure `HeartbeatCadence.kt`
   (behavior-preserving; public `controlConnected`/`onControlStateChanged`
   API unchanged so ControlAgent + DiagnosticsScreen are untouched)
   plus `HeartbeatCadenceTest.kt` (6 tests incl. the SLOW_MS < 600s
   watchdog invariant). `git am`-ready onto chaba-phone main@8d22bc6.
   **Compile unverified** — con01 has no JDK/Android SDK.
3. **Board request** raised for operator apply (dispatch-guard blocks
   git push even to foreign-repo dispatch branches — confirmed).

## Blocked / not done

- **Live done-when** (beats ~15/5min apart per
  `~/.local/state/phone-app-heartbeat.json` on idc03): phone is
  OFFLINE — live `/phone-status` shows app heartbeat age ~24.7ks
  stale, `ws_state=down`, `battery_pct=2` discharging, tailnet down,
  watchdog `ssh_fail_age` ~24ks. Third+ dispatch hitting the
  chaba-phone tailnet-down window; verify must wait for the device.
  Effective spacing once a build with bc8a39c installs will be
  ~9min/~5min, not 15min.

## How to verify

```
# landed feature on canonical main:
ssh <host-with-checkout> 'cd ~/CascadeProjects/chaba-phone && \
  git fetch origin -q && git show origin/main:app/src/main/java/dev/chaba/phone/agent/HeartbeatAgent.kt | grep -n "SLOW_BEAT_MS\|controlConnected"'
# expect SLOW_BEAT_MS=540_000 + controlConnected/onControlStateChanged

# watchdog constraint:
grep APP_HB_MAX_AGE scripts/host/idc03/phone-watchdog.sh   # default 600
curl -s https://idc03.taila0626a.ts.net:10000/phone-status | jq .watchdog.app_heartbeat_age_s

# apply test patch (operator):
cd ~/CascadeProjects/chaba-phone && git am <patch> && \
  ./gradlew :app:testDebugUnitTest --tests '*HeartbeatCadenceTest*'
```

spec_coverage:
  - item: "HeartbeatAgent cadence input fast=5min / slow=~15min fed by ControlAgent connection state"
    status: done
    note: "landed bc8a39c on origin/main; slow=9min — watchdog APP_HB_MAX_AGE=600s verified (repo script + live /phone-status); spec fallback clause applies"
  - item: "transition rules: connect->slow cadence, disconnect->immediate beat + fast; never skip a beat"
    status: done
    note: "landed bc8a39c; additionally unit-tested by delivered patch (edge-idempotency cases)"
  - item: "first beat after service start stays fast"
    status: done
    note: "FIRST_BEAT_MS=45s + initial controlConnected=false in landed code"
  - item: "respect existing battery_exempt/doze logic unchanged"
    status: done
    note: "bc8a39c diff touches only cadence/sleep loop + Diagnostics events; battery fields unchanged"
  - item: "server side no change; VERIFY watchdog tolerates slow gaps or adjust"
    status: done
    note: "verified live: APP_HB_MAX_AGE=600s <15min so slow capped at 9min; no server change needed; rationale posted to card comms"
  - item: "done-when: beats ~15min apart with socket up / 5min down via phone-app-heartbeat.json timestamps on idc03"
    status: partial
    note: "live verify blocked — phone offline (heartbeat stale ~6.8h, battery 2%, tailnet down); will read ~9min/~5min once bc8a39c build installs"
  - item: "unit tests for cadence transition if the project has agent tests"
    status: partial
    note: "tests authored + patch committed (a328971 content) but not landed — operator-gated (no dispatch push authority); compile unverified, no JDK/SDK on con01"

lessons:
  - "Check the TARGET repo's origin log before implementing cross-repo cards: a parallel Devin Fleet dispatch landed this card's core (bc8a39c) ~11min before this session — card 09:37, commit 09:43, dispatch 09:54. Same-card dispatch races are real; `git ls-remote`+clone log is the cheapest dedup."
  - "chaba-phone heartbeat slow cadence is hard-capped by idc03 watchdog APP_HB_MAX_AGE=600s — any interval >=10min re-arms adb pokes. 9min (540s) is the landed max; do not spec 15min again without also bumping the watchdog."
  - "chaba-phone remains tailnet-down/dead (battery 2%, heartbeat stale ~6.8h) — phone-dependent done-whens should expect multi-hour/day blocks; ship code+tests and mark live-verify pending."
  - "dispatch-guard blocks `git push` even for foreign-repo dispatch branches — durable deliverable is always a format-patch under docs/ssot/jobs/ plus a board request to an operator host."
