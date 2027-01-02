# Dispatch outcome — chaba-phone-status-signals (2027-01-02, idc02)

## Summary

Re-dispatch of `chaba-phone-status-signals`. The code work was already
complete and — critically — **already landed on chaba-phone
`origin/main@ba5a9ba`** by the OPS-3754 tony-dell session (per the
card's answered request: "Landed directly on chaba-phone origin/main
(6be6864, 6ae16f1 + ba5a9ba); verified 140/140 tests + assembleDebug
green"). This dispatch audited the landed tree against the spec
line-by-line, confirmed full coverage, and found one orphaned commit
plus the two remaining environmental blockers (publish + phone
reachability). No code changes were needed or possible from this
worktree (chaba-phone is a foreign repo; dispatch-guard blocks
pushes).

## What I verified on origin/main@ba5a9ba

Clone: `.dispatch-scratch/chaba-phone-repo` (gitignored).

- `DebugServer.status()` emits every spec field: DeviceOps.statusJson
  vitals merged via runCatching JSONObject copy
  (batt_pct/batt_status/batt_temp_c/wifi_ip/wifi_rssi/uptime/
  last_gps — keys confirmed in DeviceOps.statusJson), `agents{}` from
  `Diagnostics.statusSnapshot()` with `{chip,detail,ts,age_s}`,
  `control{connected,retries,last_push,last_push_age_s}`,
  `heartbeat.last_beat`, `screen_capture`, `mic_gated`, `earpiece`,
  `service_running` + `voice_active` (ws_state kept for compat),
  `dcim` via `DcimSync.status(context)`, plus version/persona/
  input_mode/uptime_s/log_tail.
- `Diagnostics.statusSnapshot()` exists (Diagnostics.kt:96).
- All part-2 agent emitters present; spot-checked DcimSync
  (off/run/done+Stats), and diffed every touched file vs the stale
  `feat/debug-status-signals@5225cd7` — main is a strict superset
  (has 597caff-equivalent emits the branch lacks).
- `DiagnosticsScreen` renders 14 agent rows, all resolving live chips
  via `Diagnostics.statusOf` or computed voice/ctrl/hb fallbacks.
- `DebugServerTest` (ba5a9ba) asserts the enriched contract:
  service_running, screen_capture, agents.debugsrv
  {chip,detail,ts,age_s}.
- `feat/debug-status-signals` is NOT an ancestor of main but its
  diagnostics content is fully superseded; the branch is stale.

## New finding — orphaned commit (carded OPS-4041)

`29b8db4` "fix(revive): gate Termux focus-stealing paths on device
idle state" lives only on `feat/debug-status-signals`. Main's
`DeviceOps.reviveTermux` (~line 275) is still the unguarded 4-path
version — every auto-revive pops TermuxActivity foreground during
active use. Filed `chaba-phone-revive-idle-gate-land` (OPS-4041) with
the full spec so the fix survives branch cleanup; landing routes
through the OPS-3754 release session like everything else.

## Blockers (environmental, not spec)

- **Publish**: update channel serves `0.9.137+bb472ab`
  (builtAt 2027-01-01T03:45Z) — 7 commits behind main, predates all
  diagnostics work. Release ownership is consolidated to the tony-dell
  OPS-3754 session (focus-inbox 2026-12-31-175424); this dispatch must
  not publish.
- **Phone**: `/phone-status` shows app heartbeat ~44.8ks stale, ssh
  fail ~12.4h, tailnet_up=no, watchdog mode=guard. Live on-device
  `GET /status` verify impossible until the phone re-tails AND a
  post-ba5a9ba build is installed.
- **Build/test re-run**: idc02 has no JDK or Android SDK (same as
  mn01 per the 2026-12-30 diag-cmd job note). The landing session's
  140/140 + assembleDebug on the exact merged commits stands as the
  verification; ba5a9ba is test-only on top.

## Deliverables

- `docs/ssot/jobs/infrastructure/2027-01-02-chaba-phone-status-signals-landed-verify-pending.yml`
  — audit trail: what's on main, what's blocking live verify, verify
  hints for the next session.
- Card OPS-4041 filed for the orphaned revive fix.
- Card comms posted with the audit summary.
- No repo commits to chaba-phone (nothing to land — already on main);
  this worktree carries only docs.

## How to verify

- Code: `git -C <chaba-phone clone> show
  main:app/src/main/java/dev/chaba/phone/agent/DebugServer.kt` —
  status() body; `app/src/test/.../DebugServerTest.kt:98-108`.
- Channel: `curl https://idc03.taila0626a.ts.net:8447/chaba-phone/version.json`
  — when gitSha passes ba5a9ba the enriched build is published.
- Phone: `curl https://idc03.taila0626a.ts.net:10000/phone-status` —
  when app heartbeat fresh AND version >= the post-ba5a9ba build,
  `curl http://<phone>:8001/status` should return the full enriched
  JSON (agents/control/heartbeat/dcim/vitals).

spec_coverage:
  - item: "Enrich GET /status: merge DeviceOps.statusJson fields (batt_pct/batt_status/batt_temp_c/wifi_ip/wifi_rssi/uptime/last_gps)"
    status: done
    note: "on main@ba5a9ba — status() merges vitals JSONObject; keys verified in DeviceOps.statusJson"
  - item: "agents{} snapshot of every Diagnostics.statusOf entry {chip,detail,ts}"
    status: done
    note: "statusSnapshot() at Diagnostics.kt:96; /status emits {chip,detail,ts,age_s} per src; DebugServerTest asserts"
  - item: "control channel state (isConnected/retries/lastPush age)"
    status: done
    note: "control{connected,retries,last_push,last_push_age_s} from ChabaService.controlAgent"
  - item: "heartbeat last beat"
    status: done
    note: "heartbeat.last_beat from ChabaService.heartbeatAgent.lastBeat"
  - item: "screen_capture granted, mic_gated, earpiece"
    status: done
    note: "top-level fields in status(); test asserts screen_capture"
  - item: "service_running + voice_active distinction (ws_state conflation fix)"
    status: done
    note: "service_running=ChabaService.running, voice_active=voiceSession!=null; ws_state kept; test asserts service_running"
  - item: "dcim sync last result"
    status: done
    note: "dcim:DcimSync.status(context) — permission/api_key/tracked/last_run/last Stats"
  - item: "Diagnostics.statusSnapshot() accessor"
    status: done
    note: "Diagnostics.kt:96 — synchronized copy of statuses map"
  - item: "DcimSync instrumentation (run start/done/fail + last Stats)"
    status: done
    note: "off(no key/perm)/run(scanning)/done ok|warn emits verified on main"
  - item: "LocationTracker (start/stop/fix accept)"
    status: done
    note: "up/off/ok emits present; file identical to audited feat version"
  - item: "WakeWord (init/detect/fail)"
    status: done
    note: "up/off/err + detect emits; file identical to audited feat version"
  - item: "Recorder"
    status: done
    note: "main has err emits on ALL fail paths incl. minBuf/WavWriter (superset of 597caff)"
  - item: "ScreenCapture (consent granted/denied/projection stopped/capture fail)"
    status: done
    note: "main has warn/err emits on all 4 capture fail paths + granted/denied/onStop"
  - item: "DebugServer (start/stop/accept-loop death — rate-limit dropped-peer logs)"
    status: done
    note: "up/off/err emits + 60s-window drop rate-limit with suppressed count on main"
  - item: "KeepAliveWorker"
    status: done
    note: "armed + revive-requested/restart-blocked events; file identical to audited version"
  - item: "every agent row on DiagnosticsScreen has a live chip"
    status: done
    note: "14 rows verified on main: voice/ctrl computed, hb/inbox/phonecmd/update/vad pre-existing, dcim/location/wake/rec/screencap/debugsrv/keepalive emitted"
  - item: "JVM suite still green"
    status: done
    note: "140/140 verified by OPS-3754 landing session on 6be6864+6ae16f1+ba5a9ba merged tree; idc02 has no JDK to re-run"
  - item: "assembleDebug builds"
    status: done
    note: "BUILD SUCCESSFUL verified by landing session on same tree"
  - item: "GET /status returns the enriched JSON on-device (live verify)"
    status: not-done
    note: "endpoint contract unit-tested (DebugServerTest) but phone runs 0.9.137+bb472ab (pre-work); publish owned by OPS-3754 session, phone tailnet-down ~12h — tracked by spec-gap card OPS-3894 + job note 2027-01-02-chaba-phone-status-signals-landed-verify-pending"

lessons:
  - chaba-phone foreign-repo dispatches can become pure audits: always `git ls-remote` + clone fresh before assuming work is needed — this card's spec was already on main via the OPS-3754 session
  - `git diff main origin/feat/...` direction matters: minus=main — the stale feat branch LACKED the 597caff-equivalent fixes that main already had; check which side is ahead before porting
  - orphan-commit check is part of landing audits: feat/debug-status-signals@5225cd7 carried unmerged 29b8db4 (revive idle-gate) — carded OPS-4041 before branch cleanup loses it
  - idc02 has no JDK/Android SDK (like mn01) — JVM-suite/assembleDebug verification for chaba-phone requires omen or tony-dell; don't burn time hunting for java
  - board-api /card rejects reused `ref:` values (OPS-3775 was taken) — omit ref to auto-allocate
