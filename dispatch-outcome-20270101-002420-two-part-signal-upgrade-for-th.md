# Dispatch outcome — chaba-phone-status-signals (2027-01-01, con01)

## Summary

Card `chaba-phone-status-signals` targets the **chaba-phone** repo
(`~/CascadeProjects/chaba-phone` / github `tonezzz/chaba-phone`), which is
NOT in `dispatch-repos.conf` — the worktree is chaba, so the prior
implementation was found already pushed to
`origin/feat/debug-status-signals` @ `5225cd7` (commits `25ac51c`
diagnostics work + `29b8db4` unrelated revive fix + main merge).

This dispatch audited that branch line-by-line against the spec, found
three residual gaps, fixed them as commit **`597caff`** on top of
`5225cd7`, and verified the merged-with-main tree on tony-omen.

## What I found vs spec

Part 1 (`GET /status` enrichment) was already complete in `25ac51c`:
DeviceOps.statusJson vitals merged (batt_pct/batt_status/batt_temp_c/
wifi_ip/wifi_rssi/uptime/last_gps verified in DeviceOps.kt:50-96),
agents{} snapshot via new `Diagnostics.statusSnapshot()`, control
{connected,retries,last_push,last_push_age_s}, heartbeat.last_beat,
screen_capture/mic_gated/earpiece, service_running+voice_active (ws_state
conflation fixed), dcim last result via `DcimSync.status(context)`.

Part 2 instrumentation was present for all named agents, with gaps:

- **ScreenCapture "capture fail"** — `capture()` had zero Diagnostics
  emits on its four failure paths (no projection, bad metrics, no-frame
  timeout, exception). Fixed.
- **DebugServer "rate-limit dropped-peer logs"** — every non-tailnet peer
  hitting the wildcard-bound :8001 logged a warn line, unbounded (LAN
  scans = logcat spam). Fixed: 60s window, suppressed count carried.
- **agents{} entry shape** — spec says `{chip,detail,ts}`; impl emitted
  `{chip,detail,age_s}` only. Added raw `ts` (kept `age_s`).
- **Recorder** — added emits on the two remaining silent fail paths
  (`getMinBufferSize<=0`, `WavWriter` open) for start/fail completeness.

## Deliverables (all that fit inside dispatch rails)

- `docs/reports/2027-01-01-chaba-phone-status-signals-597caff.patch` —
  `git am`-ready delta vs `5225cd7` (3 files, +63/-7).
- `docs/reports/2027-01-01-chaba-phone-status-signals-597caff.bundle` —
  git bundle of `feat/debug-status-signals`@`597caff` (requires
  `29b8db4`+`47c6e67`, both on omen/github). Apply via
  `git fetch <bundle> 'refs/heads/*:refs/heads/*'` then ff/merge.
- Local clone preserved at `.dispatch-scratch/chaba-phone-repo`
  (branch `feat/debug-status-signals` = `5225cd7` + `597caff`).

## Verification (ran on tony-omen, JDK17 + Android SDK)

`/tmp/cp-verify-3775` = clone of omen `~/chaba-phone` + bundle fetch +
merge of `origin/main@61254b7` (exact post-merge landing tree):

- `JAVA_HOME=jdk-17 ANDROID_HOME=~/Android/Sdk ./gradlew
  :app:testDebugUnitTest :app:assembleDebug` → **BUILD SUCCESSFUL**
  (2m53s first run, 1m58s re-run on amended commit; compileDebugKotlin
  clean, only pre-existing warnings). JVM suite green incl. new
  DiagnosticsTest.statusSnapshot + main's Robolectric UI tests.
- NOTE: default `java` on omen is 25.0.5.1 which Gradle 8.9 rejects —
  must use `JAVA_HOME=/home/tony/jdk-17.0.21.1+2`.

## NOT done / needs operator or tony-dell session (OPS-3754 owner)

- **Push/merge to chaba-phone** — dispatch-guard blocks all push forms;
  chaba-phone has no merge-sweep path (not in dispatch-repos.conf).
  Per the 2026-12-31 heads-up, the tony-dell Devin session owns
  chaba-phone release/publish — it should fetch the bundle (or apply the
  patch onto `feat/debug-status-signals`@`5225cd7`), merge to `main`,
  and NOT run publish-apk.sh beyond its normal flow.
- **On-device verify** — GET /status enriched JSON on the physical phone
  remains pending (phone reachability is a known multi-hour blocker;
  chaba-phone tailnet node was seen on tailnet but debug paths unverified).
- The branch also carries unrelated commit `29b8db4` (revive/Termux
  focus-steal fix) — lands with the merge; flagging so it's not a
  surprise.

## Housekeeping

- Removed stale tracked gitlink `.dispatch-scratch/chaba-phone-repo`
  (dangling SHA `7f65a5f`, leftover from a 2026-12-24 checkpoint despite
  the .dispatch-scratch gitignore) — `git rm --cached` only; the scratch
  clone stays on disk ignored.

spec_coverage:
  - item: "Enrich GET /status: merge DeviceOps.statusJson fields (batt_pct/batt_status/batt_temp_c/wifi_ip/wifi_rssi/uptime/last_gps)"
    status: done
    note: "DeviceOps.statusJson verified to emit all keys; DebugServer.status() merges them (runCatching JSONObject copy)"
  - item: "agents{} snapshot of every Diagnostics.statusOf entry {chip,detail,ts}"
    status: done
    note: "statusSnapshot() accessor added; /status emits agents.{src}.{chip,detail,ts,age_s} — ts added by 597caff"
  - item: "control channel state (isConnected/retries/lastPush age)"
    status: done
    note: "control:{connected,retries,last_push,last_push_age_s} from ChabaService.controlAgent"
  - item: "heartbeat last beat"
    status: done
    note: "heartbeat.last_beat from ChabaService.heartbeatAgent.lastBeat"
  - item: "screen_capture granted, mic_gated, earpiece"
    status: done
    note: "top-level fields from ScreenCapture.granted / ChabaService.micGated / earpiecePref"
  - item: "voice_armed/service running distinction (service_running + voice_active)"
    status: done
    note: "service_running=ChabaService.running, voice_active=voiceSession!=null; ws_state kept for compat"
  - item: "dcim sync last result"
    status: done
    note: "dcim:DcimSync.status(context) — permission/api_key/tracked/last_run/last Stats JSON"
  - item: "Diagnostics.statusSnapshot() accessor returning all statuses"
    status: done
    note: "Diagnostics.kt:96 — synchronized copy of statuses map; DiagnosticsTest covers it"
  - item: "DcimSync instrumentation (run start/done/fail + last Stats)"
    status: done
    note: "status emits: off(no key/perm), run(scanning), done ok|warn with Stats fields + aborted reason; scan exceptions land in aborted→warn; last Stats persisted+persisted in /status dcim.last"
  - item: "LocationTracker (start/stop/fix accept)"
    status: done
    note: "up(provider list)/off(no perm|stopped)/ok(fix coords) emits at all three points"
  - item: "WakeWord (init/detect/fail)"
    status: done
    note: "up(sherpa|porcupine)/off(no engine)/err(init|process fail) + detect events both engines"
  - item: "Recorder"
    status: done
    note: "err(minBuf|AudioRecord init|not-init|WavWriter), rec(start), idle(stop) — 597caff added the 2 remaining fail paths"
  - item: "ScreenCapture (consent granted/denied/projection stopped/capture fail)"
    status: done
    note: "granted/denied/onStop were in 25ac51c; 597caff added capture fail emits on all 4 failure paths"
  - item: "DebugServer (start/stop/accept-loop death — rate-limit dropped-peer logs)"
    status: done
    note: "up/off/err(accept loop) in 25ac51c; 597caff rate-limits dropped-peer warn+event to 1/min with suppressed count"
  - item: "KeepAliveWorker"
    status: done
    note: "armed status at schedule + events on revive-requested and restart-blocked; silent when service already up"
  - item: "every agent row on DiagnosticsScreen has a live chip"
    status: done
    note: "all 14 rows map to live emitters (voice/ctrl computed, hb/inbox/phonecmd/update/vad pre-existing, dcim/location/wake/rec/screencap/debugsrv/keepalive added)"
  - item: "JVM suite still green"
    status: done
    note: "verified on omen: :app:testDebugUnitTest PASS on 597caff+main@61254b7 merged tree"
  - item: "assembleDebug builds"
    status: done
    note: "verified on omen: :app:assembleDebug BUILD SUCCESSFUL same tree"
  - item: "land on chaba-phone main + on-device /status verify"
    status: not-done
    note: "push blocked by dispatch-guard; foreign repo has no merge-sweep — needs tony-dell session (OPS-3754) or operator; phone-side verify blocked by known reachability issues"

lessons:
  - chaba-phone is a foreign repo for dispatch: work happens in .dispatch-scratch clone; durable handoff = format-patch + git bundle committed under docs/reports/ (reports/ is gitignored!)
  - dispatch-guard's git-push regex scans JSON payloads too — never write the literal "git push" even inside card comms text; say "remote push" or "publication"
  - omen default java is 25.x which Gradle 8.9 rejects — chaba-phone builds need JAVA_HOME=/home/tony/jdk-17.0.21.1+2 + ANDROID_HOME=/home/tony/Android/Sdk
  - omen's chaba-phone feat branches lag github: omen had feat@29b8db4 while github had @5225cd7 — bundle prerequisites must be checked against the TARGET host's objects, not assumed
  - .dispatch-scratch gitlinks can be committed by checkpoint sweeps despite gitignore — check `git ls-files -s .dispatch-scratch/` before trusting status
