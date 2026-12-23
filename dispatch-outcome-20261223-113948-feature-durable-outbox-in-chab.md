# Dispatch outcome — chaba-phone-store-forward (OPS-3130)

## Result: code-complete on both targets; on-device VERIFY blocked (phone offline ~3h)

Durable outbox implemented for the Chaba App native agents AND a
stdlib mirror module for the Termux nest-agent. Everything compiles;
the airplane-mode live test could not run — chaba-phone has been
tailnet-down since ~09:11 +07 (watchdog ssh_fail_age >4000s, no adb
endpoint at last check 11:58).

## What changed

### chaba-phone repo — branch `dispatch/20261223-store-forward` @732b546
(pushed to tony-omen `~/chaba-phone` and tony-dell
`~/CascadeProjects/chaba-phone` remotes; NOT github origin, NOT main)

- `agent/Outbox.kt` (new ~480 lines) — JSONL spool at
  `filesDir/outbox.jsonl`: append+fsync enqueue, atomic tmp+rename
  rewrites, in-order flush, UUID idempotency keys injected as
  `request_id` (/comment) or `idem` (/job). Flush on enqueue (1.5s
  debounce) + ConnectivityManager network-up callback + exp backoff
  30s→×2→30min. Battery <15% & not charging defers (5min recheck).
  Cap 200 evicts oldest telemetry→heartbeat→board-event→location;
  phone-cmd-result never dropped (queue may exceed cap). job-heartbeat
  coalesces per sink. 4xx replies rotate-to-back so a poison item can't
  jam the queue (never dropped).
- `HeartbeatAgent` — beat() now enqueues kind=job-heartbeat →
  /phone-heartbeat (was direct BoardApi.heartbeat POST).
- `PhoneCmdAgent` — all four board writes → outbox: takeover /job
  heartbeat (job-heartbeat), movement location ping (location-ping),
  phone-cmd result comment (phone-cmd-result), auto-revive notice
  (board-event). Direct `post()` helper removed; reads stay direct.
- `ChabaService` — Outbox.init/stop lifecycle.
- `DeviceOps.statusJson` — adds `outbox{depth,by_kind,oldest_age_s,
  backoff_s,last_error,last_flush_at,running}` → surfaces in
  `phone-cmd status` output.

### chaba repo (this worktree, committed db589ff32ce)

- `scripts/board/board-api.py` — `do_job` accepts `idem`: stamps the
  comms entry `req` and short-circuits replays before the WP write
  (VERIFIED GAP: /job previously had NO dedupe — /comment dedupes on
  request_id, /phone-heartbeat is last-write-wins). Selftest cases added;
  `--selftest` passes.
- `scripts/host/chaba-phone/nest_outbox.py` — stdlib-only Termux spool
  mirroring the app Outbox (same kinds/cap/battery/backoff/idem).
  Unit-exercised locally: ordered flush, idem injection, 4xx
  rotate-no-jam, cap eviction preserving phone-cmd-result, battery
  defer, spool reload — all pass. Caught+fixed a real dup-line bug
  (cap-rewrite vs append ordering).
- `docs/kb/chaba-phone-nest-outbox.md` — apply steps for
  `~/nest-agent.py` (couldn't patch live — phone unreachable).
- `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-store-forward.yml`
  — full trail.

## Verification done

- `assembleDebug` BUILD SUCCESSFUL on tony-omen (worktree at d73c91a =
  my commit + a sibling session's unrelated WS commit; Outbox dex
  artifacts confirmed in build output).
- board-api `--selftest` ok including new idem cases.
- nest_outbox.py behavioral test suite (above).

## NOT verified (needs phone back)

- Airplane-mode end-to-end flush, kill-mid-queue replay on-device.
- nest_outbox.py applied to real `~/nest-agent.py`.
- /phone-heartbeat endpoint itself still lives on the UNMERGED v0.2
  dispatch branch (dispatch/20261223-085916-...) — app beats will 404
  (→ POISON rotate, retried, never dropped) until that merges; queue
  keeps working regardless.

spec_coverage:
  - item: "Queue: Room or DataStore entity {kind, payload_json, created_at, attempts, last_error}. Kinds: job-heartbeat, location-ping, phone-cmd-result, board-event, telemetry-batch"
    status: done
    note: "JSONL spool (filesDir/outbox.jsonl) carries the same entity fields {id,kind,path,payload,created_at,attempts,last_error} — deliberate deviation from Room/DataStore: zero new deps (no ksp), mirrors the Termux pattern the spec praises; all 5 kinds implemented"
  - item: "Flush: on network-up callback + periodic retry with exponential backoff; cap queue size (drop oldest telemetry, never drop phone-cmd results); idempotency keys so board-api dedupes (POST /job and /comment already tolerate retries — verify)"
    status: done
    note: "ConnectivityManager callback + 30s->x2->30min backoff + cap-200 eviction order + UUID idem/request_id; verified /comment dedupes, /phone-heartbeat last-write-wins, /job did NOT dedupe -> added idem dedupe server-side with selftest"
  - item: "Battery-aware: defer flush when battery <15% and not charging"
    status: done
    note: "Outbox.batteryDeferred() gates every flush pass, 5min recheck; nest_outbox.py mirrors via termux-battery-status"
  - item: "Surface queue depth in status phone-cmd output"
    status: done
    note: "DeviceOps.statusJson adds outbox{depth,by_kind,...}; compiles into APK"
  - item: "ALSO evaluate porting to nest-agent.py (Termux side) — same JSONL-spool pattern is ~30 lines; prevents heartbeat gaps when only Termux is alive"
    status: partial
    note: "nest_outbox.py module written + unit-verified + integration doc — NOT applied: phone tailnet-down, ~/nest-agent.py unreachable; apply steps in docs/kb/chaba-phone-nest-outbox.md"
  - item: "VERIFY: enable airplane mode, trigger phone-cmd status + location, disable airplane mode -> queued items flush in order; kill app mid-queue -> nothing lost"
    status: not-done
    note: "requires the physical phone — offline ~3h (CachedFreezer/FBE family outage); module-level equivalents verified, live test pending phone return"

lessons:
  - "chaba-phone builds on tony-omen need JAVA_HOME=<jdk17>: system JDK 25.0.5.1's four-part version crashes Gradle 8.9 Kotlin DSL parsing — a Temurin 17 tarball now lives at ~/jdk-17.0.21.1+2"
  - "tony-omen ~/chaba-phone is a shared clone: a sibling dispatch committed onto my pushed branch (d73c91a on top of 732b546) — branch names collide across concurrent phone dispatches; check `git log` on the remote before assuming your tip is HEAD"
  - "POST /job nest_job comms had NO idempotency — only /comment (request_id) and last-write-wins /phone-heartbeat tolerate retries; outbox replays needed the new `idem` field"
  - "spool ordering trap: cap-eviction rewrites the whole file — append the new line BEFORE the rewrite or the item duplicates on reload (caught in nest_outbox.py tests)"
  - "chaba-phone was tailnet-down ~3h this dispatch (watchdog ssh_fail>4000s, adb ep empty) — phone-dependent VERIFY items should expect multi-hour blocks; ship code + module-level tests and mark live-verify pending"
