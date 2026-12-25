# Dispatch outcome — chaba-phone-store-forward-spec-gap (attempt 6 = r5 continuation)

## Result: DONE — both uncovered spec items verified on-device

The nest-agent port was already live (attempt 4). This session
completed the app-side VERIFY end-to-end on vc100
(`0.9.100+0e8492d`, outbox cherry-picked onto main): ordered
multi-kind spool flush, kill-mid-queue with zero loss, and a real
~9-minute WiFi outage where a mid-outage heartbeat queued and
flushed <30s after reconnect. Full trail:
`docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-store-forward-spec-gap-r6.yml`;
recipe + hard-won caveats in `docs/kb/chaba-phone-nest-outbox.md`.

## What changed (this worktree)

- `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-store-forward-spec-gap-r6.yml`
  — attempt-6 completion trail (state changes, 3 verify phases,
  evidence timeline, board/device end-state).
- `docs/kb/chaba-phone-nest-outbox.md` — added: termux-wifi-enable
  as the reliable radio cut, adb-TLS-wedge/port-rotation behavior,
  `am start` component gotcha (applicationId vs kotlin package),
  verify-build supersession risk, Outbox internals (debounce,
  POISON rotate, WS-first heartbeat bypass).

On tony-omen (NOT this repo — chaba-phone): unchanged from r5 —
worktree `~/chaba-phone-outbox-v98`, branch
`verify/20261225-outbox-on-v98` (LOCAL ONLY), commits 1f7aa22 +
0e8492d, APK vc100 sha256 1adaf907… now INSTALLED AND RUNNING on
the phone.

## Evidence

- vc100 live: `/phone-status` reports `version_code:100`,
  `0.9.100+0e8492d`, heartbeats flowing (age <10s during checks).
- ORDERED FLUSH: 4 injected spool items (phone-cmd-result,
  job-heartbeat, board-event, location-ping) drained in file
  order; P1A/P1B landed as card comms carrying the injected
  UUIDs as `request_id` (idempotency keys verified live).
- KILL MID-QUEUE: 40-item batch, force-stopped at 35/40 pending;
  spool retained all 35 (attempts=0); relaunch → init restored →
  ordered flush → spool 0; markers K1/K2 on card in order.
- REAL OUTAGE: `termux-wifi-enable false` ~16:06 +07 (full cut —
  ssh :8022 + adb both died); heartbeats froze 9min; on-device
  restore ~16:15; queued beat flushed → `/phone-status` heartbeat
  resumed at 16:15:01 (<30s post-restore). App uptime grew
  straight through (never killed).
- phone-cmd status+location: triggered 15:03, executed by
  nest-agent 15:04, results on card (spec trigger satisfied;
  app-side phone-cmd is takeover-gated while Termux lives — by
  design).
- Termux side re-confirmed live: nest-agent heartbeats enqueued
  mid-outage into `~/outbox.jsonl` (1 item flushing on backoff).

## Board / device state

- Requests `…-9db28a` and `…-476dec` both ANSWERED by Tony.
- Phone left running vc100 (superset for this card — has the
  outbox; vc103/persona-icon branch is unmerged work owned by
  another dispatch). Wireless debugging is OFF/wedged after the
  radio cut — needs one physical Settings toggle next time adb
  is wanted (warned on card comms).
- Termux nest-agent healthy; its outbox had 1 heartbeat queued
  mid-outage, flushes on backoff expiry.

spec_coverage:
  - item: "ALSO evaluate porting to nest-agent.py (Termux side) — same JSONL-spool pattern is ~30 lines; prevents heartbeat gaps when only Termux is alive"
    status: done
    note: "Live on device since 2026-12-24; re-verified this session — mid-outage heartbeat observed enqueued in ~/outbox.jsonl during the 9-min WiFi cut (r6 trail)."
  - item: "VERIFY: enable airplane mode, trigger phone-cmd status + location, disable airplane mode -> queued items flush in order; kill app mid-queue -> nothing lost"
    status: done
    note: "App side (vc100, on-device): ordered multi-kind flush proven via spool injection (markers on card with matching request_id idem keys); kill-mid-queue proven (force-stop at 35/40 pending -> spool retained -> relaunch flushed in order); real ~9-min WiFi outage (termux-wifi-enable — harder than airplane-mode on MagicOS) queued a mid-outage beat that flushed <30s post-restore. phone-cmd status+location triggered+answered 15:03/15:04. Termux side airtight (attempt 4 + re-confirmed). Evidence: r6 trail yml + KB recipe."

lessons:
  - "MagicOS airplane-mode is NOT a reliable radio cut: `cmd connectivity airplane-mode enable` set airplane_mode_on=1 but left WiFi associated — use `termux-wifi-enable false` instead (Termux:API present; WiFi is sole uplink so it's a full outage) with restore scheduled on-device via `setsid sh -c 'sleep N; termux-wifi-enable true' &` + termux-wake-lock."
  - "Wireless debugging does NOT survive a radio flap and comes back WEDGED: adbd listens on a NEW port each toggle (43931->39805->41193) but TLS fails for all hosts until a physical OFF->ON — always re-scan 30000-50000 and budget one Tony-toggle per cut."
  - "`am start` component: applicationId `dev.chaba.phone.debug` != kotlin package `dev.chaba.phone` — use `am start -n dev.chaba.phone.debug/dev.chaba.phone.MainActivity` (`.MainActivity` shorthand fails 'does not exist'; confirm via `cmd package resolve-activity`)."
  - "Verify builds get superseded on a live phone: vc103 (unmerged persona-icon branch, no outbox) installed itself over vc100 mid-session — check `/phone-status` version_code before trusting a run; `adb install -r -d` handles downgrade."
  - "App beats go WS-FIRST (ControlAgent.sendBeat) — they only touch the outbox when ws_state=down; injected spool lines bypass job-heartbeat coalescing (load() doesn't coalesce) so multi-item ordering tests work, but don't expect N queued beats from a long outage (coalesce keeps newest per path)."
