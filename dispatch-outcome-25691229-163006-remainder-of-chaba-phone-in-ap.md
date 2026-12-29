# Dispatch outcome — chaba-phone diagnostics screen spec-gap remainder

Card: `chaba-phone-in-app-diagnostics-screen-ws-1b2266-spec-gap`
Dispatch: `25691229-163006-remainder-of-chaba-phone-in-ap` on tony-dell
Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-diag-screen-merge-verify.yml`

## Result: merged to chaba-phone local main + build green on tony-omen; release + live verify operator/device gated

The uncovered item was the parent card's done-when. Investigation showed
the prior dispatch's gap commit (`2f20a07` on
`omen/dispatch/20261229-diag-screen-gap`) had NEVER been merged —
`origin/main` was still `8d22bc6` five hours after Tony answered the
parent card's merge request ("Merge on tony-dell: git fetch omen, merge
…, publish per repo convention", 11:15; recorded but no session ran it).

This dispatch executed the merge half of that instruction:

- `git merge --no-ff omen/dispatch/20261229-diag-screen-gap` into
  `~/CascadeProjects/chaba-phone` local `main` → merge commit **f8d0914**
  (parents `39287fe` heartbeat-cadence tests + `2f20a07` diag gap).
  Clean auto-merge; `HeartbeatAgent.kt` keeps both the
  `HeartbeatCadence` extraction and the new Diagnostics instrumentation.
- Build re-verified on the merged tree: rsync to
  `tony-omen:~/chaba-phone-verify-merge`,
  `JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2
  ./gradlew :app:assembleDebug :app:testDebugUnitTest` → **BUILD
  SUCCESSFUL 3m32s, all 8 suites green (61 tests, 0 failures)**,
  `app-debug.apk` 55MB. APK mirrored to
  `/tmp/chaba-phone-apk/app-debug-f8d0914.apk` on tony-dell.

Code-level check for the live clause: `VoiceSession.scheduleReconnect()`
emits `Diagnostics.event("voice", "reconnect #N in Xms")` synchronously
on every reconnect schedule and the screen refreshes on a 2s tick — a
forced reconnect lands in the feed well within seconds once the build
is on the device.

## Blocked / not done

- **Origin push + publish**: dispatch-guard denies `git push` (no
  `approved-push` marker in task dir). `publish-apk.sh` additionally
  requires HEAD==origin/main. Board request raised on this card with
  the exact operator steps (push main → `scripts/publish-apk.sh` on
  tony-omen → ~vc121; phone self-updates via UpdateAgent prefetch).
- **Live done-when** (open app → Diagnostics per-agent cards + feed;
  forced reconnect row within seconds): needs the published build ON
  the phone plus screen access. Phone state at 16:45: app alive and
  heartbeating (vc118 `8d22bc6`, battery ~90%, wifi, last beat ~10min)
  but NO remote path — tailnet adb :5555 unreachable, mDNS silent,
  phoneapp edge 502 (Termux sshd dead ~13h), app DebugServer is
  loopback-only behind that dead proxy. Same device-gate the last two
  dispatches hit; it is now the ONLY remaining step after publish.

spec_coverage:
  - item: "done-when: Diagnostics shows per-agent state + feed; forced reconnect in feed within seconds; build green"
    status: partial
    note: "build green DONE on merged tree f8d0914 (omen: assembleDebug + 61/61 unit tests); merge to chaba-phone local main DONE per Tony's 11:15 direction; live UI verify blocked — publish is push-gated (board request raised) and phone has no remote UI/shell path this session"

lessons:
  - "Answered board requests on a parent card do NOT self-execute — the diag-gap merge sat undone ~5h after Tony's 'merge on tony-dell' answer because 'answer recorded but no active action'; a spec-gap dispatch is often the session that must run the operator-directed step."
  - "git merge of two already-verified chaba-phone branches can be clean even when both touched HeartbeatAgent.kt — but always re-read the merged file (cadence edge-beat vs Diagnostics events) and rebuild; textual auto-merge ≠ semantic correctness."
  - "chaba-phone reachability split: the APP heartbeat (tailnet→idc03) can be fresh while every remote-control path is dead — adb :5555, mDNS, Termux phoneapp proxy, loopback DebugServer. 'Phone online' in /phone-status does NOT imply debuggable."
  - "dispatch-guard's git-push deny regex also matches the literal string inside curl -d comment bodies — rephrase card comms ('vcs push', 'push to origin is guard-denied') or the comment itself gets blocked."
  - "Build-verify recipe that worked end-to-end unattended: rsync whole repo (incl .git — versionCode needs rev-list) to tony-omen scratch dir, add sdk.dir local.properties, JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew :app:assembleDebug :app:testDebugUnitTest (~3.5min)."
