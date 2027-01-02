---
category: operations
type: runbook
---

# Phone Screen -> TV Cast Lane (chaba-phone -> Chromecast)

Cast the Honor phone's live screen to `media_player.tony_tv_cast` (the
Chromecast built into the TrueID box on tony-ha) with the phone as the
only host in the data path — no omen/dell relay.

Card: `phone-screen-to-tv-hls-cast`. Canonical code:
`scripts/host/chaba-phone/{cast-hls.sh,hls-serve.py}` (on-device),
`scripts/phone/cast-tv.sh` (host control), `phoneapp.py` `/api/cast_*`.

## Architecture

```
phone (HONOR NAA-LX2, Termux uid)
  cast-hls.sh  ── rish -c 'screenrecord --time-limit 3 seg.mp4'   (shell uid via Shizuku)
             └─ ffmpeg -i seg.mp4 -c copy -f hls -> live.m3u8 + seg_*.ts
                    in /sdcard/Android/data/com.termux/files/cast-hls/
  hls-serve.py ── read-only GET/HEAD /hls/* on :8010
                    binds 127.0.0.1 + LAN IP + tailnet IP
  ~/cast-hls.on flag gates BOTH leaves via chaba-services.conf
        require-path (svc.sh spawns them only while it exists)

host (tony-dell etc.)
  cast-tv.sh start -> ssh touch flag -> wait live.m3u8 -> HA wake plug
                    -> media_player.play_media http://<phone-LAN-IP>:8010/hls/live.m3u8
```

Why segmented mp4->HLS: screenrecord v1.3 on MagicOS 9 has NO
`--output-format` flag — mp4 container only, moov-at-end, so a raw
Annex-B pipe does not exist (verified on-device 2026-12-30). Each
`--time-limit N` run produces a complete mp4; ffmpeg remuxes it
(`-c copy`, no re-encode) into the live playlist. ffmpeg flags that
matter: `append_list` (grow across invocations), `omit_endlist` (stay a
LIVE playlist — without it every run writes `#EXT-X-ENDLIST`),
`independent_segments`. ffmpeg's `delete_segments` does NOT reap old
`.ts` files across separate invocations — cast-hls.sh's python janitor
(drops `seg_*` older than 10min each cycle) owns cleanup (verified on
tony-dell ffmpeg 8.0.1, 2026-12-31).

## One-time setup (manual — needs hands on the phone)

1. **Thaw the phone** if Termux is frozen (CachedFreezerManager: screen
   off + locked freezes the whole Termux UID — ssh banner timeout is the
   signature). Unlock once; phone-watchdog on idc03 recovers via adb
   when wireless debugging is on.
2. **Install Shizuku** APK (github.com/RikkaApps/Shizuku release) on the
   phone.
3. **Start Shizuku** via wireless debugging (Settings > Developer
   options > Wireless debugging — already enabled as a developer; port
   is ephemeral, the Shizuku starter app handles discovery). Shizuku
   survives reboot; the starter app re-arms it.
4. **In Termux**: `pkg install rish` — gives shell-uid (2000) command
   exec through Shizuku.
5. **Deploy the stack** (ships cast-hls.sh + hls-serve.py + conf entries;
   inert until the flag exists):
   `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 -e phone_action=deploy-stack -e phone_apply=true -e card_id=<CARD>`
   (or deploy-app for phoneapp.py /api/cast_* endpoints separately).
6. **Verify on-device**:
   `ssh -i ~/.ssh/id_ed25519_phone_dell -p 8022 tony@100.92.65.6 'rish -c "id -u"'` -> `2000`
7. **DHCP reservation** for the phone's WiFi MAC on the router — the LAN
   IP floats (seen .78/.80/.92); hls-serve rebinds on change but the
   Chromecast holds the URL it was given, so a mid-cast IP change kills
   the stream. Reservation makes the cast URL stable.

## Daily use

```bash
scripts/phone/cast-tv.sh start           # arm + wake TV + play
scripts/phone/cast-tv.sh start --phone-only   # arm pipeline, skip HA/TV
scripts/phone/cast-tv.sh status          # flag/procs/playlist/player
scripts/phone/cast-tv.sh url             # current stream URL
scripts/phone/cast-tv.sh stop            # flag off + media_stop
```

`start` verify-after-act: polls `media_player.tony_tv_cast` until
`playing|buffering|paused` (up to 30s) — a bare HTTP 200 from
play_media is not proof. `stop` removes the flag (pipeline exits within
one ~3s segment; :8010 closes) then `media_player.media_stop`.

From the phone itself: phoneapp `POST /api/cast_start|cast_stop` +
`GET /api/cast_status` (WebAPK surface; flag-only — TV playback still
goes through cast-tv.sh/Ada).

## Limits (v1, accepted)

- **CachedFreezerManager**: screen off + keyguard locked freezes the
  Termux UID -> capture dies. Keep the phone awake/unlocked during a
  cast (termux-wake-lock is held but does NOT defeat Honor's freezer).
- **Video only** — screenrecord has no audio.
- **Latency** ~SEG(3s) + remux + Chromecast buffer ≈ 5-9s glass-to-glass.
  `CAST_SEG=2` trades more remux churn for ~1-2s less latency (env knob).
- **TV plug**: `switch.plug_tv` may be off; cast-tv.sh turns it on and
  polls up to ~2min for the Chromecast entity.
- Shizuku dead mid-cast -> rish fails -> capture backs off 5s and
  retries; self-heals when Shizuku restarts. Deps-missing at start ->
  idle-loop re-probing every 60s (no svc hot-spin).

## Security notes (SEC-3569)

- phoneapp :8000 stays bound to 127.0.0.1 + tailnet ONLY — the cast
  lane adds NO routes there and NO LAN bind.
- hls-serve.py :8010 is a separate process, GET/HEAD only, serves ONLY
  `/hls/{live.m3u8,seg_*.ts}` (flat names, ext allowlist, no listing,
  no writes) — bound to LAN IP because the Chromecast must reach it.
- The flag file `~/cast-hls.on` is the single on/off switch: absent =
  zero cast processes, zero LAN listener.

## Troubleshooting

| symptom | check |
| --- | --- |
| cast-tv start: phone unreachable | first run `cast-tv.sh status` — it probes DebugServer :8001. If THAT also fails AND `tailscale status` shows the phone offline, the phone is fully dark (powered off / dead battery / off-site — seen 2027-01-02, >13h), NOT just Termux-frozen: no remote revive exists, needs physical power-on. If DebugServer answers but ssh doesn't, it's the CachedFreezerManager freeze — unlock phone once; check idc03 phone-watchdog |
| cast-tv start: "phone is NOT on the home LAN" | fail-fast pre-flight (added 2027-01-01): phone has ssh+tailnet but no `CAST_LAN_PREFIX` (default `192.168.2.`) IPv4 — it is on a NAT'd network (e.g. 172.20.10.x hotspot/extender) the Chromecast cannot reach. Rejoin home wifi; `CAST_LAN_PREFIX` env overrides the expected prefix |
| ssh banner timeout, :8000 dead, tailnet ping OK | Termux UID frozen (CachedFreezerManager). Before physical unlock, try the native app's DebugServer — it lives OUTSIDE the Termux cgroup and stays up: `curl -H 'X-Debug-Token: <DEBUG_TOKEN from phoneapp.py>' http://100.92.65.6:8001/cmd -d '{"cmd":"revive"}'` then `{"cmd":"status"}` for live wifi_ip. revive did NOT thaw a deep freeze on 2026-12-31 but costs nothing to try; `/selftest` is a full health probe. adb poke via phone-watchdog remains the reliable thaw |
| phone alive but cast impossible | check `/cmd status` wifi_ip — the Chromecast can ONLY reach the phone on the home LAN (192.168.2.x). NAT'd networks (iPhone-style hotspot 172.20.10.x, extender in router mode) are unreachable inbound even though the phone reaches them outbound. Phone must rejoin home wifi before cast-tv.sh start |
| live.m3u8 never appears | `tail ~/.svc-state/cast-hls.log`; `rish -c 'id -u'` on phone (want 2000 = Shizuku up); `pkg install rish` |
| playlist appears, TV black | `cast-tv.sh status`; curl `http://<lan-ip>:8010/hls/live.m3u8` from tony-dell; TV plug/entity state |
| works then dies on lock | CachedFreezerManager — keep phone unlocked/awake |
| stream freezes mid-cast | phone LAN IP changed (no DHCP reservation) — hls-serve rebinds but Chromecast keeps old URL; restart cast |
| stale segments eating storage | janitor drops seg_* older than 10min each cycle; CASTDIR on /sdcard |

## Files

- `scripts/host/chaba-phone/cast-hls.sh` — capture->HLS loop (svc leaf)
- `scripts/host/chaba-phone/hls-serve.py` — read-only :8010 server (svc leaf)
- `scripts/host/chaba-phone/chaba-services.conf` — `cast-hls` + `hls-serve` entries (flag-gated)
- `scripts/phone/cast-tv.sh` — host-side start/stop/status/url
- `scripts/host/chaba-phone/phoneapp.py` — `/api/cast_status|cast_start|cast_stop`
- `ansible/playbooks/phone-node.yml` — `deploy-stack` ships all of the above
