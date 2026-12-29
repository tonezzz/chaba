# Dispatch outcome — chaba-phone adaptive heartbeat cadence (attempt 2)

Card: `chaba-phone-adaptive-heartbeat-cadence-d-316910`
Dispatch: `20261229-120941-repo-chaba-phone-heartbeatagen` on con01
Prior dispatch: `20260929-095448` (see `dispatch-outcome-20261229-095448-repo-chaba-phone-heartbeatagen.md`)
Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-verify.yml` (addendum_20261229-120941)
Patch: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-tests.patch`

## Result: patch verified (compile + 6/6 tests); merge still operator-gated

This dispatch ran because Tony answered the prior board request at
10:45 — "Apply patch on chaba-phone checkout, run unit tests, merge to
main" — and re-queued the card. What I did:

1. Re-verified chaba-phone `origin/main` — still `8d22bc6`, unchanged
   since the first audit. Feature commit `bc8a39c` (adaptive cadence,
   slow=9min under watchdog `APP_HB_MAX_AGE=600s`) remains landed.
2. Fresh clone + `git am` of the committed test patch — applies
   CLEANLY (local commit `888494b` on `dispatch-test-verify`).
3. **Compile+test verified without Android SDK** — con01 has no
   JDK/Android SDK, so I downloaded Temurin JRE 21 + kotlin-compiler
   2.0.21 + JUnit 4.13.2 into `.dispatch-scratch/toolchain` and ran:
   - `kotlinc -jvm-target 17` on `HeartbeatCadence.kt` +
     `HeartbeatCadenceTest.kt` — clean compile, zero warnings
     (both files are pure JVM, no android imports).
   - `JUnitCore dev.chaba.phone.agent.HeartbeatCadenceTest` —
     **OK (6 tests)** in 0.014s.
   - Caveat: `HeartbeatAgent.kt` itself was NOT compiled (needs
     android.jar); only the extracted pure-JVM files were exercised.
     Full `./gradlew :app:testDebugUnitTest` still requires a host
     with the Android SDK.
4. `git push` of the verified branch — **dispatch-guard BLOCKED**
   (same as first dispatch; foreign-repo pushes are not allowed from
   dispatch sessions). Merge-to-main remains operator-gated.
5. Raised board request `cadence-test-patch-now-compile-test-veri-e721f9`
   with options; recommended "dispatch an operator-host session to
   apply+merge".
6. Live state re-checked: `/phone-status` watchdog v3.12, phone still
   offline — ssh fail age ~32.3ks, tailnet down,
   `app_heartbeat_age_s=873` (stale > 600s window). Device done-when
   remains blocked on phone power/connectivity.

## What changed in this worktree

- `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-verify.yml`
  — appended `addendum_20261229-120941` with verification evidence,
  the guard block, and live-state snapshot (commit `8f5a596`).
- `.dispatch-scratch/` — chaba-phone clone + toolchain (gitignored
  scratch, not part of the deliverable).

## How to verify

```
# patch applies + tests pass (any host, no Android SDK needed):
cd <chaba-phone checkout> && git checkout main && git am \
  <repo>/docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-heartbeat-cadence-tests.patch
# then either ./gradlew :app:testDebugUnitTest (needs SDK) or the
# standalone kotlinc+JUnit path documented in the trail addendum.

# live cadence once a bc8a39c build is installed and phone online:
curl -s https://idc03.taila0626a.ts.net:10000/phone-status | jq .app
# expect beat spacing ~540s with ws-control up, ~300s after drop
```

spec_coverage:
  - item: "HeartbeatAgent cadence input fast=5min / slow=~15min fed by ControlAgent connection state"
    status: done
    note: "landed bc8a39c on chaba-phone main@8d22bc6; slow=9min — watchdog APP_HB_MAX_AGE=600s verified live again this dispatch (v3.12, stale flag at age 873s); spec fallback clause applies"
  - item: "transition rules: connect->slow, disconnect->immediate beat + fast; never skip a beat"
    status: done
    note: "landed bc8a39c; transition rules now unit-tested — 6/6 JUnit pass this dispatch"
  - item: "first beat after service start stays fast"
    status: done
    note: "FIRST_BEAT_MS=45s + initial controlConnected=false in landed code; covered by test 'starts fast so first beat proves liveness early'"
  - item: "respect existing battery_exempt/doze logic unchanged"
    status: done
    note: "bc8a39c touches only cadence/sleep loop + Diagnostics events; battery fields unchanged (prior audit)"
  - item: "server side no change; VERIFY watchdog tolerates slow gaps or adjust"
    status: done
    note: "re-verified live 12:10: watchdog v3.12, APP_HB_MAX_AGE=600s; slow capped at 9min; no server change needed"
  - item: "done-when: beats ~15min apart with socket up / 5min down via phone-app-heartbeat.json timestamps on idc03"
    status: not-done
    note: "blocked — phone offline ~9h (ssh_fail_age 32.3ks, tailnet down, battery dead); effective spacing will be ~9min/~5min once a bc8a39c build installs; spec's 15min superseded by watchdog constraint"
  - item: "unit tests for cadence transition if the project has agent tests"
    status: partial
    note: "tests authored + compile/test VERIFIED this dispatch (6/6 pass via standalone kotlinc/JUnit); still not merged to chaba-phone main — push is dispatch-guard blocked, operator request raised"

lessons:
  - "dispatch-guard also scans heredoc/command TEXT for 'git push' — a doc-append containing the literal string gets rejected; write such content via the edit/write tools instead."
  - "Pure-JVM Kotlin files in an Android project can be compile+test verified on a JDK-less host: download Temurin JRE + kotlin-compiler zip + junit/hamcrest jars (~250MB total) and run kotlinc/JUnitCore directly — no Android SDK needed when the files have no android imports."
  - "Same-card dispatch re-queues happen when Tony answers a request — check card comms + answers.jsonl FIRST; the prior dispatch's patch/trail may already cover most of the spec."
  - "chaba-phone still tailnet-down (ssh fail ~9h, heartbeat stale) — phone-dependent done-whens remain multi-hour/day blocked; ship verified code and mark live-verify pending."
