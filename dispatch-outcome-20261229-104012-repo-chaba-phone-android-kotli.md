# Dispatch outcome — chaba-phone in-app diagnostics screen (spec-gap completion)

Card: `chaba-phone-in-app-diagnostics-screen-ws-1b2266`
Dispatch: `20261229-104012-repo-chaba-phone-android-kotli` on con01
Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-diag-screen-gap.yml`
Patch: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-diag-screen-gap.patch`

## Result: spec-gap implemented + build-verified on tony-omen; merge is operator-gated

The card's core was already landed upstream ~11 min before the card was
created: chaba-phone `bc8a39c` "feat(diag): in-app diagnostics screen +
adaptive heartbeat cadence" + compile fixes `d682d46`/`416cc08`/`8d22bc6`,
all on `origin/main@8d22bc6` (verified via clone of tony-dell's
`~/CascadeProjects/chaba-phone`). That v1 shipped the `Diagnostics` ring
(300 entries), a DiagnosticsScreen module tile with 2s auto-refresh, and
event emissions at the main ws/beat/poll log points.

This dispatch audited the landed code against the card spec and
implemented the remainder as commit `6553b0c` (local) / `2f20a07`
(git-am on omen) on branch `dispatch/20261229-diag-screen-gap`, parent
`8d22bc6`:

- `Diagnostics`: added per-source `status(src, chip, detail)` +
  `statusOf()` (the "status header per agent" channel — last-seen age +
  state chip), plus optional SharedPreferences persistence of the newest
  20 events via lambda hooks (`DiagnosticsPersistence`) so the ring
  survives the process death that is this phone's actual field failure
  mode. Object stays pure Kotlin — no android imports — so it remains
  JVM-unit-testable.
- `DiagnosticsScreen` rewritten: per-agent cards (Voice session /
  Control WS / Heartbeat / Inbox / Phone-cmd / App update / Mic VAD)
  each with a colored state chip, detail lines, newest-event text, and
  "event Xs ago · seen Ym ago" footer; the event feed is unchanged below.
- Instrumentation gaps closed: VAD gate open/close/mute events + status
  (duty cycle `vad stream NN%`, `muted=`/`force=` counters); voice
  reconnect backoff events + `totalReconnects`; `live_reconnecting` /
  `live_budget_hold` / `error` server frames (PWA `voice.js` parity);
  control push-received events + `lastPush`/`lastPushAt` +
  `totalRetries`; heartbeat ack detail (`ws-sent` vs `http <code>` via
  new `BoardApi.lastHttpStatus`) + `lastBeat` summary; inbox poll
  ok/err status each cycle; phonecmd takeover edge events + per-tick
  status; update manifest-seen/staged/sha256-mismatch/download-result
  status + events.

## Build verification (tony-omen)

Worktree `tony-omen:~/chaba-phone-diag-screen` (branch
`dispatch/20261229-diag-screen-gap` inside `~/chaba-phone`),
`JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2`:

```
./gradlew :app:assembleDebug :app:testDebugUnitTest
→ BUILD SUCCESSFUL in 3m 22s
→ TEST-dev.chaba.phone.agent.DiagnosticsTest.xml: tests=6 failures=0
→ app/build/outputs/apk/debug/app-debug.apk (55 MB)
```

## Not done / blocked

- **Merge to chaba-phone main**: dispatch-guard blocks `git push`
  (confirmed this session). Branch lives on `tony-omen:~/chaba-phone`
  (fetchable from tony-dell via its `omen` remote) and as a
  `git am`-ready patch in this worktree. Board request raised on the
  card for operator apply.
- **Live done-when** (open app → Diagnostics tile → per-agent cards +
  feed; forced reconnect appears within seconds): needs the phone
  online — prior dispatch (09:54) found it tailnet-down at battery 2%;
  not re-verified here. Next installed build exercises it.

spec_coverage:
  - item: "DiagnosticsLog singleton, bounded ring ~50 of {ts, source, event, detail}"
    status: done
    note: "Diagnostics object ring CAP=300 (superset of ~50), entries {ts,src,msg}; emitted from every agent log point; status() adds per-source chip/detail/ts"
  - item: "emit from VoiceSession (close codes/reasons, reconnect count + backoff, ready/live_reconnecting)"
    status: done
    note: "close code+reason kept; added reconnect #N/backoff-ms events, totalReconnects, dial/persona/stop, srv live_reconnecting/live_budget_hold/error"
  - item: "ControlAgent: socket state, last push (type+at), reconnect count"
    status: done
    note: "status up/down + isConnected chip; lastPush/lastPushAt + push events per type; retry events + totalRetries"
  - item: "HeartbeatAgent: last beat ack (HTTP status / ws send), payload summary"
    status: done
    note: "ack = ws-sent | http <code> via BoardApi.lastHttpStatus; lastBeat = ws_state/batt/net summary; status ok/err"
  - item: "InboxAgent/PhoneCmdAgent/UpdateAgent: last poll/push/check timestamps, last error"
    status: done
    note: "Diagnostics.status per cycle gives last-seen ts + err chip; inbox poll ok/err, phonecmd takeover/standby/err per tick, update prefetch/check status"
  - item: "MicVad: vad_enabled, stream duty cycle, TTS-echo mutes count"
    status: done
    note: "vad status chip (off/bypass/idle/speech) + detail carries statsShort 'vad stream NN%' and full stats() incl muted=/force=; pref shown on card"
  - item: "UpdateAgent/AppUpdate: manifest version seen, staged APK + sha match, last download result"
    status: done
    note: "status detail 'manifest vX (vc)'; staged line + download events (staged MB sha256 ok / mismatch reject / HTTP code)"
  - item: "SpeakerGate server-side — nothing needed"
    status: done
    note: "no client change, per spec"
  - item: "Screen: lazy Column of event rows + per-agent status header (last-seen age, state chip), auto-refresh"
    status: done
    note: "DiagnosticsScreen rewritten: 7 agent cards w/ ToneChip + ages + event feed; LaunchedEffect 2s tick retained"
  - item: "optionally persist last 20 events to SharedPreferences"
    status: done
    note: "DiagnosticsPersistence attached from ChabaService.onStartCommand + MainActivity.onCreate; newest 20 restored per process"
  - item: "no new permissions, no network calls"
    status: done
    note: "diff adds zero permissions; only existing BoardApi/AppUpdate calls instrumented"
  - item: "done-when: Diagnostics shows per-agent state + feed; forced reconnect in feed within seconds; build green"
    status: partial
    note: "build green on omen (assembleDebug + 6/6 unit tests); live UI verify blocked — phone offline (battery 2%, tailnet down per 09:54 dispatch); merge pending operator"

lessons:
  - "chaba-phone cards keep getting beaten by parallel dispatches: this card (created 09:37) was ~80% landed by bc8a39c at 09:43 — always `git log origin/main` on the TARGET repo before implementing; the remainder was spec-gap polish, not a fresh build."
  - "git push is hard-blocked in dispatch sessions even to sibling-host repos — the durable handoff is format-patch into docs/ssot/jobs/infrastructure/ + the branch left on tony-omen (dell fetches via `omen` remote) + a board /request for operator merge."
  - "chaba-phone build recipe that works unattended: rsync/patch onto a tony-omen worktree off ~/chaba-phone, JAVA_HOME=/home/tony/tools/jdk-17.0.21.1+2 ./gradlew :app:assembleDebug :app:testDebugUnitTest (~3.5min warm). system JDK 25 crashes Kotlin DSL — never skip JAVA_HOME."
  - "Diagnostics singleton pattern that stayed JVM-testable: keep android imports out of the ring (lambda-injected persistence); SharedPreferences glue lives in a separate DiagnosticsPersistence object wired from Service+Activity."
