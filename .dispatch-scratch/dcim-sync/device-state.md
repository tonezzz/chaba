# chaba-phone — Honor X5d device state (canonical)

Single source of truth for all sessions working on the Honor phone. Read at session start, update (new revision) at session end. Card hub: OPS-0061 (eval) + OPS-0075 (native app) + OPS-3008 (supervisor reconcile) + OPS-3088 (wake-word decision). Liveness must be verified live — this doc records intent/config, not current health.

## Identity
- Model: HONOR NAA-LX2 (X5d), serial AUMKBB6405107043
- Chip: MT6768/Helio P35, 4GB RAM, 64GB storage, Android 15 / MagicOS 9.0.0.354
- Tailnet name: chaba-phone (was honor-x5d), IP 100.92.65.6
- LAN IP: DHCP — .78 -> .79 (verify live; ssh alias uses tailnet IP so immune)

## Access paths (verified 2026-12-22)
- ssh: `ssh honor-phone` from tony-dell -> 100.92.65.6:8022, user u0_a218, key ~/.ssh/id_ed25519 (dell). Termux sshd. VERIFIED WORKING (pre-reboot).
- adb: idc03 `~/platform-tools/adb` -> `adb connect 100.92.65.6:5555` (device shows as 100.92.65.6:5555). ALSO tony-macbook USB path exists.
- scrcpy: /tmp/scrcpy-linux-x86_64-v5.1/scrcpy on dell
- Command channel: card honor-phone-devnest-edge-eval comms `phone-cmd: <cmd>`; TWO agents can answer — Termux nest-agent.py (all verbs) and native Chaba App PhoneCmdAgent (status|location|photo|mic|wake, takeover-only). Native agent probes 127.0.0.1:8000+:8022 and stays quiet while Termux answers. TAKEOVER VERIFIED 2026-12-22 eve: Termux killed -> native agent answered status, refused exec-class, heartbeat POST /job honor-x5d 200.
- phoneapp: http://<phone>:8000/kanban — only while Termux alive; kanban browse is ALSO covered natively by the app's Board module (WebView -> hosted board2) since 2026-12-23
- Native app: dev.chaba.phone.debug (Chaba App) — github.com/tonezzz/chaba-phone (private). Build: JDK17 ~/tools/jdk-17* on omen, SDK ~/Android/Sdk. Install: scp APK to idc03 + `~/platform-tools/adb install -r`.

## Native app state (v0.4.0, versionCode 5 — installed + verified 2026-12-22 eve)
- ChabaService FGS running; VoiceSession WS accepted under NEW key chaba-phone (session 385b101c4b, caller=chaba-phone). NOTE: prior build used rotated Termux-spike key (401s since SEC-3013) — fixed by dedicated key.
- v0.4.0 features LIVE-VERIFIED on-device: IdentityGate (BiometricPrompt STRONG auto-fires on service start; prompt rendered, cancel path graceful; fingerprint-success not physically testable remotely — owner_asserted round-trip proven via standalone WS client), PTT hold-to-talk (persisted toggle, HOLD->RELEASE verified), LocationTracker (3min/50m LocationManager fixes -> /job honor-x5d heartbeats + >300m movement pings), PhoneCmdAgent takeover (full E2E exercised).
- Wake-word: PTT done; Porcupine = scaffold seam only (PORCUPINE_KEY flag, WakeWord.kt stub) — decision card OPS-3088 (AccessKey+SDK vendoring vs commit to server-VAD).
- Repo: github branch dispatch/v040-identity-location-ptt (d36b429) — merge to main is Tony call. Omen ~/chaba-phone main has v0.4.0 commits 63d3f4d+a58c822 but its git line is an unrelated unpushed scaffold; canonical = GitHub.
- Permissions granted via pm grant: CAMERA, FINE/COARSE_LOCATION, RECORD_AUDIO, POST_NOTIFICATIONS, USE_BIOMETRIC, USE_FINGERPRINT. Battery exemption whitelisted via `dumpsys deviceidle whitelist`.
- FGS type mask is dynamic — camera/location types activate only after service restart post-permission-grant.

## ACTUAL supervisor architecture (verified 2026-12-22 ~20:00 — differs from OPS-3008 original spec)
- start-all.sh = idempotent launcher; pgrep-guards each service, NO flock yet
- svc.sh <name> <cmd> = per-service respawn wrapper: crash -> backoff 5s x6 -> 30s cap -> respawn. NOT a daemon — one wrapper per service
- Services under svc.sh: phoneapp.py, dcim-sync-loop.sh, nest-agent.py (board-watch.py RETIRED 2026-12-23, telemetry.py RETIRED 2026-12-23 — see offload status)
- sshd :8022 runs DIRECT (self-daemonizes, not under svc.sh) — only nest-agent heal() covers it
- board-watch.py: RETIRED 2026-12-23 (OPS-3127) — native InboxAgent covers it; script kept at ~/board-watch.py, backup of launcher ~/start-all.sh.pre-offload-20261223
- telemetry.py: RETIRED 2026-12-23 (OPS-3127 item2 / OPS-3149) — residual fields descoped (no consumer); script kept at ~/telemetry.py, ~/telemetry.jsonl + ~/status.json remain as FROZEN history (status.json still served 200 by phoneapp but no longer updates); backups ~/start-all.sh.pre-telemetry-retire-20261223 + ~/nest-agent.py.pre-telemetry-retire-20261223; nest-agent.py patched same day (telemetry.py removed from heal SERVICES; last_gps() gated on file mtime <1h)
- boot: ~/.termux/boot/00-start.sh -> start-all.sh
- nest-agent.py heal() STILL checks leaf services redundantly (calls start-all.sh) — reconcile = strip leaf checks, keep sshd watch OR move sshd under `sshd -D` + svc.sh

## Termux-offload status (card chaba-phone-termux-offload / OPS-3127 — audited 2026-12-23 ~13:45 ICT, mn01 dispatch attempt 2)

Per-service verdict vs native Chaba App. App source: omen ~/chaba-phone main @0f55d01 + unmerged dispatch branches (persona-icon-menu, store-forward, fix/fgs-typeless-mask0); installed build v0.7.2-autostart vc10 per chaba-app-v0-2 soak comms.

| Termux service | Native replacement | Status |
|---|---|---|
| board-watch.py — /board/attention 120s -> termux-notification | InboxAgent: /board/needs-you 3min, kind request|ask -> Android notif (id=43), SharedPrefs dedup, tap->inbox | DONE — RETIRED 2026-12-23: svc wrapper+child killed, start-all.sh line removed (backup ~/start-all.sh.pre-offload-20261223), no respawn. Live-fire proven 12:02 (v0-2 verify, notif id=43). |
| telemetry.py — 60s JSONL ~/telemetry.jsonl + ~/status.json (batt/wifi/net/tel-op/mem/storage/accel/light/orientation/gps@10min) | HeartbeatAgent POST /phone-heartbeat 5min {batt%,status,exempt,net,ws_state,uptime} (endpoint merged origin/master 14:14, deploys on served-checkout pull); LocationTracker GPS 3min/50m -> /job honor-x5d; DeviceOps.status on-demand (batt-temp, wifi-rssi, last gps); nest-agent /job heartbeat 15min (batt%,wifi ip/rssi,last gps) | DONE — RETIRED 2026-12-23 (OPS-3149): consumer sweep found NO remote reader of telemetry.jsonl and only a liveness probe (no vitals parse) for status.json; residual fields batt_temp/wifi-detail/net_ip/data_state/tel+sim operator/mem_avail/storage_free/accel/light/orientation descoped — no consumer; re-add path = ~3-line HeartbeatAgent.kt statfs/sensor additions if a consumer appears. svc wrapper+child killed, sup line removed, nest-agent.py patched (heal SERVICES + last_gps mtime gate), verified zero procs after heal window. |
| dcim-sync-loop.sh — 30min rsync /sdcard/DCIM -> con01:~/immich-import/android-honor via phone->con01 ssh key | NONE yet | NOT DONE — follow-up card: MediaStore scan + direct Immich API upload (x-api-key; con01 tailnet :2283 or photos.surf-thailand.com/api). Removes rsync + con01 key from phone. |
| phoneapp.py :8000 — PWA /kanban, /compose, /needs-you, /files, /status.json, board-api proxy, whisper/vision/viz/compose proxies | Board module (WebView -> https://tony-dell.taila0626a.ts.net/apps/board2/, edge /apps/board-api) + NeedsYouScreen/InboxScreen native (BoardApi /board/needs-you + /respond + /action); VoiceSession = native WS | PARTIAL — kanban UI DONE 2026-12-23 on branch dispatch/25691223-134914-board-webview @4b617c3 (vc13/0.7.5, rebased on origin/main 52632ca; card chaba-phone-board-webview-module): verified on-device — board2 renders 361 cards live, GET+POST /apps/board-api 200 from WebView, reload works with ALL Termux pkgs force-stopped. Merge to main is Tony call; compose/viz/files/status.json remain Termux residual. |
| nest-agent.py — phone-cmd all verbs + heal() | PhoneCmdAgent (takeover-only) + ControlAgent /ws-control push + HeartbeatAgent | DONE — takeover E2E verified 2026-12-22; Termux copy now fallback/exec layer. |
| sshd :8022 + exec/nmap/arbitrary scripts | none | STAYS BY DESIGN — repair shell layer. |

End-state today: Termux dead => lost = sshd/exec/nmap, phoneapp residuals (compose, viz, files browser, status.json — frozen since telemetry.py retired), dcim photo sync. Still working = voice, needs-you/inbox + notifications, kanban board (Board module WebView->board2, pending merge), phone-cmd (native takeover), heartbeat/location, persona lanes. Periodic remote vitals now = nest-agent /job honor-x5d 15min + HeartbeatAgent /phone-heartbeat 5min (once board-api pulls the merged endpoint) + LocationTracker /job GPS pings.

Watchdog interplay verified: phone-watchdog phoneapp_ok is a POST-RECOVERY probe only (writes phoneapp_post_recovery into /phone-status) — phoneapp death does NOT trigger adb pokes; HeartbeatAgent beats are the liveness channel (scripts/host/idc03/phone-watchdog.sh, deployed idc03 copy same pattern).

## Credential registry (NAMES ONLY)
- dell -> phone: ssh pubkey id_ed25519 in ~/.ssh/authorized_keys (3 keys — parallel sessions added theirs)
- phone -> con01: ~/.ssh/id_ed25519 (dcim-sync only — retires when native Immich upload lands, OPS-3127 item 3)
- phone -> idc03 board-api: no credential — tailnet identity tonezzzz@gmail.com (per-device scoping TODO)
- tailscale node key — revoke = kill switch
- Ada voice key: app uses file-key `chaba-phone` (apps voice+chat, ha_person=person.tony, device_id=chaba-phone TOFU-bound). SECRET lives in omen ~/.gradle/gradle.properties (ADA_API_KEY + DEVICE_ID) — build-time baked; dies on server-side rotation. Termux spike key ada-sQEC… (device termux-spike) was rotated by SEC-3013 ~21:33 and is DEAD.
- ada-voice backend additions (a12ce31c, deployed): POST /api/speakers/match (base64 PCM16 16kHz -> identify_scored); WS control owner_assertion {ok} -> owner_asserted via=biometric.

## Kill switches
- Tailscale admin: delete node chaba-phone
- nest_job honor-x5d status=cancelled (agent kill-switch wiring TODO)
- Termux force-stop kills Termux stack; native Chaba App keeps phone-cmd capture alive (that's its purpose)
- Chaba App force-stop kills voice+phone-cmd until reopened (BootReceiver restarts FGS on reboot only)

## Known limitations
- Phone rebooted 2026-12-22 ~22:56 for Termux restore; FBE lockscreen gates BOOT_COMPLETED -> Termux:Boot, Tailscale AND app BootReceiver all wait for first unlock. Phone went dark ~23:11 until physical power-on+unlock (needs-input filed on spec-gap card).
- PowerGenius/CachedFreezerManager is Honor's freezer — deeper than generic doze
- Background cam/mic needs native foreground service — EXISTS (v0.4.0)
- Load ~16-18 sustained on P35 — watch thermals
- Phone lockscreen: adb `input keyevent 82` + swipe up dismisses (no PIN prompt observed 2026-12-22 — recheck; face/PIN may re-engage)
- `pkill -f <pattern>` in a Termux ssh session kills the session's own sh -c cmdline — kill by explicit pid list
- Parallel chaba-phone dispatches share ONE debug package id (dev.chaba.phone.debug) — `adb install -r` races; versionCode collisions happen (board-webview + wake-word both took vc11; main later hit vc12). Verify `dumpsys package` versionName before trusting on-device state.

## Session protocol
START: read this doc + card comms_tail=40. VERIFY live state. WORK via phone-cmd or ssh; comms-note changes. END: update doc + card comms. Multiple sessions ARE active — claim card before hands-on work.

## History
- 2026-12-18: full remote setup verified E2E
- 2026-12-22: reboot found+revived; MDDB doc created; svc.sh/start-all.sh architecture discovered; board-watch.py added; OPS-3008 reconcile carded; Phase-0 WS voice spike DONE (OPS-3000 closed by Tony)
- 2026-12-22 eve: Chaba App v0.1.0->v0.2.1 pilot installed; v0.3.0 phone-cmd native channel built+verified
- 2026-12-22 late eve: v0.4.0 — identity gate + location tracker + PTT + wake-word scaffold; takeover E2E verified; credential fix (chaba-phone key); backend a12ce31c deployed; source pushed to github branch dispatch/v040-identity-location-ptt; OPS-3088 wake-word decision carded; phone dark pending physical unlock post-reboot
- 2026-12-23: v0.7.x line landed on omen main (heartbeat agent, inbox notifications, phonecmd revive, persona tiles, multipath WS, control /ws-control, store-forward outbox on dispatch branch); installed v0.7.2-autostart vc10; OPS-3127 offload audit — board-watch.py retired (InboxAgent covers), dcim->Immich + kanban-WebView follow-ups carded
- 2026-12-23 late: OPS-3149 — telemetry.py RETIRED after consumer sweep (no remote telemetry.jsonl reader; status.json only feeds watchdog liveness probe); residual fields descoped; nest-agent.py patched (heal SERVICES minus telemetry.py, last_gps mtime-gated); ~/telemetry.jsonl + ~/status.json kept as frozen history; /phone-heartbeat endpoint merged to origin/master same day (was 404ing since v0.7 install — beats now land once idc03 served checkout pulls)
- 2026-12-23 p.m.: chaba-phone-board-webview-module (OPS-3127 item4) — 'board' module added: BoardScreen WebView -> https://tony-dell.taila0626a.ts.net/apps/board2/ (edge /apps/board-api, no Termux). Branch dispatch/25691223-134914-board-webview @4b617c3 in tony-dell ~/CascadeProjects/chaba-phone (push guard-blocked in dispatch — local branch for Tony/merge). vc13/0.7.5 debug build verified on-device via CDP: 361 cards render, GET+POST /apps/board-api 200, reload OK with all Termux pkgs force-stopped. TESTING.md gained section K (TC-K1..K4).
