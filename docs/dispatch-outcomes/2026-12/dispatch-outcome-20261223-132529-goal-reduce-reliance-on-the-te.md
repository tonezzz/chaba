# Dispatch outcome — chaba-phone-termux-offload (OPS-3127)

Date: 2026-12-23 · Runner: mn01 (attempt 2) · Card: `chaba-phone-termux-offload`
Scope executed: audit + verify + retire-proven-service + manifest update +
follow-up carding. No app-repo writes (spec sequencing: chaba-app-v0-2 still
`doing`/soak on tony-omen; persona-icon-menu + store-forward + mask0 dispatch
branches still unmerged on omen main).

## What changed

- **board-watch.py RETIRED on the phone** (spec item 1 — the only item whose
  native replacement was already live-proven): InboxAgent polls
  `/board/needs-you` (superset of `/board/attention` pending_requests,
  kind=request|ask) every 3 min → Android notification id=43, SharedPrefs
  dedup, tap→inbox module; live-fired 12:02 during the v0-2 verify.
  Killed svc wrapper 23859 then child 23865 (svc.sh respawns children —
  wrapper first), removed `sup board-watch` from `~/start-all.sh`
  (backup `~/start-all.sh.pre-offload-20261223`), verified zero board-watch procs
  after the 5s backoff window; 4 svc wrappers remain
  (phoneapp, telemetry, dcim-sync, nest-agent).
- **MDDB `chaba-phone/device-state` updated** (POST /v1/add :11023 → 200):
  new "Termux-offload status" section with the per-service verdict table,
  end-state summary, watchdog-interplay note; supervisor service list,
  board-watch line, con01-key annotation, and history updated.
- **Job trail**: `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-termux-offload.yml`.
- **Follow-up cards filed (all queued)**:
  - OPS-3147 `chaba-phone-dcim-native-immich-sync` — MediaStore scan +
    Immich API upload (x-api-key; con01 :2283 / photos edge), retires
    rsync + phone→con01 key.
  - KNB-3148 `chaba-phone-board-webview-module` — 'board' module WebView →
    hosted board2 so kanban survives Termux death.
  - OPS-3149 `chaba-phone-telemetry-residual-port-or-descope` — consumer
    audit then port-or-descope telemetry.py residual fields, then retire.

## Per-item verdicts

| # | Item | Status |
|---|------|--------|
| 1 | board-watch → native notifications | **DONE** — InboxAgent live-proven; Termux service retired on-device |
| 2 | telemetry → native | **PARTIAL** — batt/net/GPS covered (HeartbeatAgent/LocationTracker/DeviceOps); sensor/mem/storage/operator fields unported, no consumer found → OPS-3149 |
| 3 | dcim-sync → native | **NOT DONE** — needs Immich API key + MediaStore agent → OPS-3147 |
| 4 | kanban UI :8000 → native/WebView | **NOT DONE** — WebView→board2 path specced → KNB-3148 |
| 5 | nest-agent heartbeat/phone-cmd | **DONE** (pre-existing — PhoneCmdAgent takeover E2E 2026-12-22) |

End-state now: Termux dead loses sshd/exec/nmap (by design), phoneapp
(kanban PWA, compose, viz, status.json), dcim sync, telemetry JSONL.
Voice, needs-you/inbox+notifications, phone-cmd takeover, heartbeat,
location, persona lanes all keep working natively.

## Verified

- Phone alive via tony-dell→honor-phone ssh; post-change pgrep: 4 svc
  wrappers, zero board-watch processes after backoff window.
- `start-all.sh` diff = exactly one line removed; backup on phone.
- Endpoint contract: `/board/needs-you` is documented superset of
  `/board/attention` pending_requests; both empty at audit time (no live
  fire possible) — coverage rests on the 12:02 notification evidence.
- Watchdog interplay: `phoneapp_ok` is a post-recovery probe only
  (records `phoneapp_post_recovery` in /phone-status); phoneapp death
  does not trigger adb pokes — HeartbeatAgent beats are the liveness
  channel (deployed idc03 script confirmed same pattern).

## Not verified / caveats

- No new request fired during this session to re-prove InboxAgent on the
  installed build (none pending); relies on v0-2's 12:02 evidence.
- Attempt-1 failure was environmental (exit=1 in ~4s on tony-omen before
  any work); this run did the full audit cleanly.
- mn01 cannot reach github.com/tonezzz/chaba-phone (no creds) and has no
  Android toolchain — app implementation correctly deferred to
  omen/con01-routed dispatches per the filed cards' specs.

spec_coverage:
  - item: "1. board-watch.py -> native: /board/attention polling -> Android notifications"
    status: done
    note: "InboxAgent covers (needs-you superset, live-fired 12:02); board-watch.py retired on-device, start-all.sh updated, manifest updated"
  - item: "2. telemetry.py -> native: battery/wifi/sensors/GPS into heartbeat"
    status: partial
    note: "vitals+GPS covered by HeartbeatAgent/LocationTracker/DeviceOps; sensor/mem/storage/operator fields unported — OPS-3149 filed for port-or-descope+retire"
  - item: "3. dcim-sync-loop.sh -> native: MediaStore scan + upload to con01 immich-import or board-api relay"
    status: not-done
    note: "no native path exists yet; OPS-3147 filed with Immich-API design (removes rsync+con01 key)"
  - item: "4. phoneapp.py kanban UI :8000 -> native screens or WebView"
    status: not-done
    note: "KNB-3148 filed: WebView->hosted board2 recommended; native kanban deferred"
  - item: "5. nest-agent.py heartbeat/phone-cmd -> native (PhoneCmdAgent v0.4.0)"
    status: done
    note: "pre-existing; takeover E2E verified 2026-12-22, ControlAgent push added since"
  - item: "STAYS IN TERMUX: sshd/exec/nmap/arbitrary scripts accepted as repair-shell layer"
    status: done
    note: "documented in device-state offload table; no action needed"
  - item: "VERIFY per item: kill Termux service, confirm native coverage, update MDDB device-state manifest"
    status: done
    note: "item1 killed+verified live; items2-4 killed nothing (coverage incomplete — documented why); manifest updated for all rows"
  - item: "COORDINATION: read OPS-0061+device-state, claim, sequence after chaba-app-v0-2 + persona-icon-menu land"
    status: done
    note: "claimed on card; zero app-repo writes while v0-2 doing; phone mutation limited to independent board-watch retirement"

lessons:
  - "svc.sh wraps each Termux service in a respawn loop — to retire one, kill the `svc.sh <name>` WRAPPER pid first, then the child; killing only the child just triggers a 5s respawn."
  - "pgrep/pkill -f self-matches the ssh remote command line (device-state already warns) — use bracket patterns like `board-watch[.]py` and `^python3` anchors, kill by explicit pid."
  - "phone-watchdog's phoneapp_ok is a POST-RECOVERY probe recording phoneapp_post_recovery into /phone-status — phoneapp death does NOT trigger adb pokes; don't panic-retire or over-engineer around it."
  - "/board/needs-you is a documented superset of /board/attention pending_requests (adds wait/stale/failed kinds) — InboxAgent's request|ask filter already covers board-watch.py's whole scope."
  - "mn01 has no github auth for private tonezzz/chaba-phone and no Android toolchain — chaba-phone app work must route to omen (JDK17+SDK) or con01; spec the build host in follow-up cards."
  - "Immich upload path for native sync: x-api-key auth, key in con01 ~/.config/secrets/immich.env; mn01 cannot ssh con01 — credential fetch must run on idc03/tony-dell/con01."
