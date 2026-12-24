# Dispatch outcome — chaba-phone-termux-offload spec-gap remainder

Card: `chaba-phone-termux-offload-spec-gap` (parent: `chaba-phone-termux-offload`, ref OPS-3127)
Date: 2026-12-25 · Executor: devin · Host: con01 · task_class: verify_only
Attempt 2 — attempt 1 (tony-omen) died exit=1 with zero commits; this run is
the verification pass the card was armed for.

## What this dispatch did

No code changes were needed — the three "uncovered" items were already
delivered by the dedicated follow-up cards the parent dispatch filed
(OPS-3147/3148/3149). This session verified each item's real state from card
comms, outcome docs, and job trails, and records the honest coverage below.

Trail: `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-termux-offload-spec-gap-verify.yml`

## Per-item findings

| # | Item | Verdict | Evidence |
|---|------|---------|----------|
| 2 | telemetry.py -> native | **DONE** | `chaba-phone-telemetry-residual-port-or-descope` (OPS-3149) verified + auto-closed 2026-12-23 14:44. telemetry.py RETIRED on honor-phone (svc wrapper+child killed, `sup telemetry` removed from start-all.sh, backup kept). Residual fields (batt_temp, wifi detail, net_ip, data_state, tel/sim op, mem_avail, storage_free, accel/light/orientation, 10-min gps) explicitly DESCOPED — consumer sweep found no remote reader of telemetry.jsonl; status.json's only consumer is the watchdog liveness probe (no vitals parsing). Vitals+GPS live natively via HeartbeatAgent `/phone-heartbeat` 5min, LocationTracker -> /job honor-x5d, DeviceOps.status on-demand. Outcome: `dispatch-outcome-20261223-134034-goal-close-out-ops-3127-item-2.md`; trail `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-telemetry-retire.yml`. |
| 3 | dcim-sync-loop.sh -> native | **DONE** | `chaba-phone-dcim-native-immich-sync` (OPS-3147) verified + auto-closed 2026-12-24 14:00. Native DcimSyncAgent (WorkManager 30min -> MediaStore.Files -> Immich `/api/assets`, dedicated `chaba-phone-dcim` API key) E2E-verified on-device 2026-12-23: 5/5 DCIM files uploaded, test asset confirmed in library; Termux dcim-sync svc killed + start-all.sh line removed (backup `~/start-all.sh.pre-dcim-retire-20261223`). rsync hop + phone->con01 ssh key eliminated. Code lives on the pimv2 line the phone actually runs (vc70) — confirmed by `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml` ("main-line builds still lack pimv2 features … dcim sync"). Outcome: `dispatch-outcome-20261223-150338-goal-photos-videos-landing-in-.md`; trail `docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-dcim-immich.yml`. |
| 4 | phoneapp.py kanban UI :8000 -> native/WebView | **PARTIAL** | WebView module built + on-device verified + branch rebased/build-verified, but NOT landed on the device. Detail below. |

## Item 4 detail — why partial, not done

Delivered (all verified at the time):

- `chaba-phone-board-webview-module` (KNB-3148): BoardScreen.kt WebView ->
  `https://tony-dell.taila0626a.ts.net/apps/board2/`, Modules.kt `board`
  entry, on-device verify with all Termux packages force-stopped — board2
  rendered 361 cards / 5 cols and board-api POSTs returned 200. Outcome:
  `dispatch-outcome-25691223-134914-goal-tony-can-browse-act-on-th.md`.
- `chaba-phone-board-webview-module-spec-gap`: branch
  `dispatch/25691223-134914-board-webview` rebased onto chaba-phone
  `origin/main@9c5f7c6`, bumped vc19/0.9.3, `assembleDebug` rc=0 on omen
  @`3e254d0`. Outcome:
  `dispatch-outcome-20261225-005451-remainder-of-chaba-phone-board.md`;
  trail `docs/ssot/jobs/kanban/2026-12-25-chaba-phone-board-webview-branch-delegation.yml`.

Not done (the remainder):

- **Push to origin still pending** — dispatch-guard blocks `git push` in
  every dispatch session; operator request
  `chaba-phone-branch-dispatch-25691223-134-8ba45f` is OPEN on
  `chaba-phone-board-webview-module-spec-gap` (held in review by it).
- **Merge to main is Tony's call** per spec — not done.
- **Phone's installed build lacks the module** — phone runs the pimv2
  line vc70 (`2026-12-25-chaba-phone-updfix-merge-main.yml`); the board
  branch targets main-line vc19/0.9.3 and was never installed. If Termux
  dies today, kanban UI is lost again (phoneapp :8000 was the only live
  kanban surface). phoneapp.py itself correctly stays for the
  /compose /viz /files /status.json residual.
- Phone was unreachable from idc03/omen/dell ~01:00 2026-12-25
  (updfix doc `blocked:` section) — install-verify may need to wait for
  watchdog revival.

Recommended remainder spec (for the auto-carded gen-2 or a human):
"Land the chaba-phone board-webview module on the build line the phone
actually runs: check whether the operator pushed
`dispatch/25691223-134914-board-webview` and whether Tony merged; if the
phone still runs pimv2-line, cherry-pick BoardScreen.kt + Modules.kt
`board` entry + ChabaHome.kt route onto that line (lines diverged —
expect conflicts, keep diff minimal, bump versionCode above installed);
build on omen with JAVA_HOME=~/tools/jdk-17.0.21.1+2; install via idc03
adb when phone reachable; verify Board tile renders board2 with Termux
force-stopped; update MDDB chaba-phone/device-state. Do NOT merge to
chaba-phone main — Tony's call."

## spec_coverage

- item: "2. telemetry.py -> native: battery/wifi/sensors/GPS into heartbeat"
  status: done
  note: "OPS-3149 verified+auto-closed 2026-12-23 — telemetry.py retired on-device; vitals+GPS native via HeartbeatAgent/LocationTracker/DeviceOps; residual sensor/mem/storage/operator fields descoped (no consumer)"
- item: "3. dcim-sync-loop.sh -> native: MediaStore scan + upload to con01 immich-import or board-api relay"
  status: done
  note: "OPS-3147 verified+auto-closed 2026-12-24 — DcimSyncAgent WorkManager->MediaStore->Immich API E2E 5/5 uploads on-device; Termux dcim-sync retired; rsync+con01 key removed; module on phone's pimv2 vc70 line"
- item: "4. phoneapp.py kanban UI :8000 -> native screens or WebView"
  status: partial
  note: "WebView module built + Termux-dead device-verified; branch @3e254d0 rebased on main@9c5f7c6 + assembleDebug-verified; push pending operator (request chaba-phone-branch-dispatch-25691223-134-8ba45f open), merge Tony-gated, installed vc70-pimv2 build lacks module — kanban-via-native not live on device"

## Verified this session

- Card + parent card + all three follow-up cards read live from board-api
  (`GET /cards`) — columns, verified flags, auto_close notes, open request.
- Job trails and outcome docs for OPS-3147/3148/3149 read in-repo.
- chaba-phone line-state cross-checked via
  `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml`
  (phone = pimv2 vc70; main-line lacks pimv2 features incl. dcim sync;
  divergent lines confirmed).
- No phone/host mutation performed — verify-only scope; nothing to kill
  or install from this session.

## Not verified / caveats

- Did not re-probe the phone (reachability doubtful per updfix doc; also
  outside worktree scope) — item-4 "not on installed build" rests on the
  updfix job doc's vc70/pimv2 statement + branch topology, not a fresh
  `dumpsys package`.
- MDDB `chaba-phone/device-state` read endpoint did not respond on
  :11023 from con01 (empty bodies) — manifest state taken from the
  child dispatches' own update claims instead.

lessons:
  - "Spec-gap remainder cards can be fully covered by cards the parent dispatch already filed — always check for dedicated follow-up cards (grep cards/ for the item's keywords) before attempting the work; this card's 3 items were all done under OPS-3147/3148/3149."
  - "chaba-phone has TWO divergent build lines: origin/main (vc18/0.9.2+) and the pimv2/persona-icon-menu-v2 line the phone actually runs (vc70). A module merged/built on one line is NOT on the device until ported or the lines merge — check which line the installed build came from before claiming on-device coverage."
  - "dispatch-guard blocks git push AND board-api mutations vary by session — chaba-phone deliverables strand as local branches on tony-dell; the fix is an operator push request on the card, and spec_coverage should mark such items done-with-delegation-note only when NO dispatch can ever do the rest."
  - "Job docs under docs/ssot/jobs/infrastructure/ are the fastest way to learn live phone state (installed versionCode, reachability) without ssh — read the newest chaba-phone-* job doc before probing."
