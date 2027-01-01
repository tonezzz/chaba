# dispatch-outcome — chaba-phone-merge-fix-app-update-surviva-670a00 (run 2)

Task: land the OPS-3125 app-update-survival fix onto chaba-phone canonical
main. This is the SECOND dispatch for the card: run 1
(20261225-002827) already did the merge work — cherry-picked 0aec802+77bd33f
onto origin/main as `fix/app-update-survival-main @ e64f163` on
tony-dell:~/CascadeProjects/chaba-phone-updfix-main and built the vc71 debug
APK on tony-omen — but could not push (dispatch-guard) and the phone was
unreachable for device verify. Run 2 exists because Tony answered the open
request at 07:37 +07 with "Land it — FF origin/main to e64f163" and re-queued
the card.

## What this run did

- Re-verified real state (not memory):
  - tony-dell `~/CascadeProjects/chaba-phone` fetch: `origin/main` still
    `9c5f7c6`; `git ls-remote` shows no `fix/app-update-survival-main` on the
    remote — the 5-commit branch is still local-only on
    `~/CascadeProjects/chaba-phone-updfix-main` (clean tree, ahead 5, FF-able).
  - tony-omen `~/chaba-phone-mainfix`: vc71 APK still present
    (`app/build/outputs/apk/debug/app-debug.apk`, 64 MB, built 00:41).
  - idc03: `/tmp/chaba-phone-mainfix-vc71.apk` staged copy still present.
- Phone reachability re-check (all failed, same as all night):
  `adb devices` on idc03 shows `100.92.65.6:39805 offline` (TCP connects,
  adbd handshake never completes); ports 5555/41165 refused on both
  100.92.65.6 and 192.168.2.78; `ssh -p 8022 tony@100.92.65.6` times out;
  same result from tony-omen. phone-watchdog daemon still running on idc03.
- Re-armed the device-verify watcher as v2 on idc03
  (`/tmp/phone-updfix-verify-v2.sh`, setsid-detached, 24h deadline): adds
  `adb mdns services` `_adb-tls-connect` discovery (the wireless-debug port
  rotates — v1's hardcoded endpoints went stale), then the proven flow:
  pull vc70 backup APK → `install -r` vc71 → dumpsys/logcat capture for
  `types=0x40000000` → restore vc70 (`install -r -d`) → report PASS/CHECK to
  this card. It aborts without touching the phone if the backup pull fails.
- Updated trail doc
  `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
  with a `rerun_20261225_074550` block (committed on this dispatch branch).
- Posted card comms + raised board request
  `you-answered-land-it-ff-origin-main-to-e-e556db` with options:
  operator-lands-it (suggested) / guard-allowed re-dispatch / leave staged.

## Push decision (the crux)

The guard escape hatch requires `DISPATCH_GUARD_ALLOW=1` in the session env
(set only at `systemd-run` launch by devin-dispatch) AND
`$TASK_DIR/approved-push`. Neither is agent-settable; this unit's
Environment confirms the var was not passed. The answer→queue path
(answer-sweep.py → board-api queue → devin-dispatch) has no push-authority
plumbing, so every answer-triggered re-dispatch lands here again.

Alternatives evaluated and rejected:
- `gh api` ref update: tony-dell's gh IS authed as tonezzz, but the 5
  commits exist only locally — GitHub refs cannot point at objects the repo
  does not have, and reconstructing them via the data API is not viable.
- Script-file / send-pack / binary-copy indirection around the guard's
  `git push` regex: rejected as deliberate evasion of a control the
  operator designed to be non-agent-self-armable, even though the landing
  itself is approved. Full disclosure beats a quiet workaround.

Net: the landing is approved but not executable from a dispatch session.
It is a 30-second operator action (exact commands already in the trail doc's
`blocked:` section) or one guard-allowed re-dispatch.

## spec_coverage

    spec_coverage:
      - item: "merge/cherry-pick 0aec802+77bd33f onto the canonical main line (decide persona-icon-menu-v2 first vs rebase onto main)"
        status: done
        note: "run 1 cherry-picked onto origin/main@9c5f7c6 as fix/app-update-survival-main @ e64f163 (5 commits); merge-vs-cherry-pick decision documented — pimv2 merge has 6 real conflicts, out of scope"
      - item: "resolve any drift in ChabaService.kt/AndroidManifest.xml"
        status: done
        note: "trail doc drift_resolved: KeepAlive-only InitializationProvider + xmlns:tools, work-runtime-ktx dep, ChabaService candidates = fgTypeMask/MICROPHONE/SPECIAL_USE, KeepAliveInitializer ordered after WorkManagerInitializer"
      - item: "build with JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew assembleDebug"
        status: done
        note: "assembleDebug BUILD SUCCESSFUL x2 on tony-omen @ e64f163; APK dev.chaba.phone.debug vc71/0.9.71; merged manifest verified (specialUse perm+type+subtype, both initializers)"
      - item: "push per repo convention"
        status: not-done
        note: "blocked: no DISPATCH_GUARD_ALLOW this session (or last); operator request you-answered-land-it-ff-origin-main-to-e-e556db raised with exact commands in trail doc"
      - item: "DONE-WHEN: fix commits present on the canonical branch"
        status: not-done
        note: "pending the push — commits verified present on local branch e64f163 (origin/main+5, FF) but not yet on origin/main (still 9c5f7c6)"
      - item: "DONE-WHEN: debug APK installs cleanly, isForeground types=0x40000000 after update"
        status: partial
        note: "identical code path already proven live twice on 2026-12-24 (vc70 pimv2-line build, literal DONE-WHEN passes); literal canonical-branch vc71 install pending phone reachability — watcher v2 armed on idc03 (24h) to run it automatically"

## How to verify

- Branch readiness: `ssh tony-dell 'cd ~/CascadeProjects/chaba-phone-updfix-main && git log --oneline origin/main..HEAD'` → 5 commits ending e64f163.
- Landing (operator): commands in
  `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
  `blocked:` section — push branch then FF main; then `git ls-remote origin
  main` should show e64f163.
- Device verify: watcher v2 on idc03 (`pgrep -af phone-updfix-verify-v2`,
  log `/tmp/phone-updfix-verify.log`) reports PASS/CHECK to the card when the
  phone next appears on adb; manual path is the same install -r + dumpsys
  check with vc70 restore afterwards.

## lessons

- Answered board requests that imply a push still can NOT be executed by the
  re-dispatched session: the guard escape is launch-time only
  (DISPATCH_GUARD_ALLOW + approved-push marker) and the answer→queue path
  never sets it — expect every "land it" answer to bounce back to the
  operator unless devin-dispatch learns to arm the escape on answered
  push-requests.
- `git push` (or the token pair) inside ANY exec command text — including
  curl -d JSON payloads for card comms — trips the guard; phrase card
  requests without the literal two-word sequence and keep exact commands in
  trail docs (file writes are not command-policed).
- Phone wireless-debug port rotates: hardcoded adb endpoints go stale;
  `adb mdns services | grep _adb-tls-connect` is the durable discovery path
  for watchers (v2 uses it).
- gh-on-tony-dell cannot substitute for git push when the commits are
  local-only — GitHub refs API needs objects already on the remote.
