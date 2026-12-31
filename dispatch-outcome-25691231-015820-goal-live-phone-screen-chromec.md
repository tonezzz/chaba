# Dispatch outcome — phone-screen-to-tv-hls-cast

Card: `phone-screen-to-tv-hls-cast` — live phone-screen -> Chromecast,
phone-only infrastructure (HONOR NAA-LX2 -> HLS -> media_player.tony_tv_cast).

## What changed (all in this worktree, dispatch branch)

New files:
- `scripts/host/chaba-phone/cast-hls.sh` — on-device svc.sh leaf. Loops
  `rish -c 'screenrecord --time-limit 3 --size 1280x720 --bit-rate 4000000 seg.mp4'`
  (shell uid via Shizuku) -> `ffmpeg -c copy -f hls` remux into
  `/sdcard/Android/data/com.termux/files/cast-hls/live.m3u8`
  (`append_list+omit_endlist+independent_segments`). Flag-gated by
  `~/cast-hls.on`, self-exits ~1 segment after flag removal, idle-loops
  (60s re-probe) while deps missing so `pkg install rish`/Shizuku start
  self-heals, stale-playlist reset keyed on flag-vs-playlist mtime,
  python janitor for .ts reaping (ffmpeg delete_segments does NOT reap
  across invocations — verified), rish wrapped in `timeout 45`, rish
  stderr log capped at 256K, termux-wake-lock best-effort.
- `scripts/host/chaba-phone/hls-serve.py` — read-only GET/HEAD server on
  :8010 bound 127.0.0.1 + LAN IPv4 + tailnet IP; serves ONLY
  `/hls/{live.m3u8,seg_*.ts}` (name regex + ext allowlist + realpath
  check, no listing/writes); `/healthz` reports `lan_ip`; re-execs on
  LAN IP change (DHCP drift until reservation lands); flag-watcher
  exits ~2s after `~/cast-hls.on` removal. SEC-3569-safe: separate
  process/bind — phoneapp :8000 untouched.
- `scripts/phone/cast-tv.sh` — host-side `{start|stop|status|url}`.
  start: ssh arm flag -> wait live.m3u8 (90s) -> hls-serve /healthz for
  LAN IP (ssh-loopback fallback) -> HA plug wake + player poll (<=2min)
  -> play_media (hls mime, video fallback) -> verify-after-act polls
  player state <=30s. `--phone-only` skips HA/TV.
- `docs/kb/phone-screen-cast.md` — full runbook (setup, daily use,
  limits, SEC-3569 notes, troubleshooting).

Modified:
- `scripts/host/chaba-phone/phoneapp.py` — `/api/cast_status` (GET) +
  `/api/cast_start`/`/api/cast_stop` (POST); flag-only, never re-touches
  mtime (cast-hls.sh uses flag-vs-playlist mtime for session reset).
- `scripts/host/chaba-phone/chaba-services.conf` — `cast-hls` +
  `hls-serve` leaves, require-path literal
  `/data/data/com.termux/files/home/cast-hls.on`, hls-serve health probe
  `http://127.0.0.1:8010/healthz`.
- `ansible/playbooks/phone-node.yml` — deploy-stack ships both new
  files (0755), backup/sha256/chmod/md5 loops updated; YAML parsed OK.
  Deploy NOT run — phone unreachable + dispatch ansible guard.
- `docs/ssot/apps/ssot.apps.android-node.yml` — Shizuku+rish
  PENDING-BRINGUP software entry, cast-lane service entry, lan_ip
  .80 (was .78), known_issues additions (freeze kills cast; DHCP
  reservation needed). YAML validated.
- `docs/ssot/apps/ssot.apps.vcast.yml` — cast-lane section entry for the
  phone lane. YAML validated.

## Verified (local/off-device)

- ffmpeg segmented HLS pipeline proven end-to-end locally: testsrc mp4
  segments -> rolling live.m3u8 (append_list, omit_endlist, windowed
  .ts). ffmpeg 8.x behavior confirmed incl. delete_segments NOT
  reaping across invocations.
- cast-hls.sh simulation under /tmp/cast-sim with stub screenrecord/rish:
  clean segment loop, live playlist sliding (MEDIA-SEQUENCE advancing),
  exits on flag removal, timeout wrapper works.
- hls-serve.py smoke test: /healthz 200 w/ lan_ip, /hls/live.m3u8 200,
  seg_*.ts 200, traversal 404, POST 501, flag removal -> process exits.
- bash -n both scripts, py_compile phoneapp+hls-serve, YAML parse all
  touched SSOT/playbook, chaba-services.conf tab-format intact.
- phoneapp.py cast_lan_ip/cast_status/cast_set reviewed; urllib/time/
  subprocess imports present.

## Blocked (needs Tony / phone recovery)

Phone is tailnet-active (direct 192.168.2.80) but ssh :8022 banner
timeout, phoneapp :8000 dead, adb refused — Termux frozen
(CachedFreezerManager/FBE signature; idc03 phone-watchdog reports
ssh=fail, outage_active). Needs physical unlock. Shizuku APK + rish not
yet installed; TV plug switch.plug_tv=off, media_player.tony_tv_cast
unavailable. Therefore: no on-device rish/screenrecord proof, no deploy,
no live cast, no latency measurement.

## How to verify (once unblocked)

1. Unlock phone; confirm `ssh -i ~/.ssh/id_ed25519_phone_dell -p 8022
   tony@100.92.65.6 'echo ok'`.
2. Install Shizuku APK, start via wireless debugging; `pkg install rish`;
   `rish -c 'id -u'` -> 2000.
3. `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03
   -e phone_action=deploy-stack -e phone_apply=true -e card_id=phone-screen-to-tv-hls-cast`
   (run on idc03); deploy-app verb for phoneapp.py if /api/cast_* wanted.
4. `scripts/phone/cast-tv.sh start` from tony-dell — expects CAST LIVE
   with player state playing/buffering; `cast-tv.sh url` prints
   http://<lan-ip>:8010/hls/live.m3u8; curl it from tony-dell -> 200.
5. `cast-tv.sh stop` — flag gone, :8010 closes, media_stop sent.

spec_coverage:
  - item: "CAPTURE: Shizuku APK + rish shell-uid screenrecord on device"
    status: partial
    note: "cast-hls.sh probes rish uid=2000 + retries; on-device install is a Tony manual step — phone frozen, Shizuku not yet installed"
  - item: "PIPELINE: screenrecord -> ffmpeg HLS live.m3u8 in svc.sh-supervised script"
    status: done
    note: "cast-hls.sh + chaba-services.conf leaf; segmented-mp4 variant per card comms correction (no --output-format on MagicOS); ffmpeg pipeline + sim verified locally"
  - item: "SERVE: separate read-only LAN HLS server, SEC-3569-safe, phoneapp :8000 stays off LAN"
    status: done
    note: "hls-serve.py :8010 GET/HEAD-only /hls/*, binds LAN+tailnet+loopback, smoke-tested; phoneapp unchanged bind"
  - item: "CAST: host script cast-tv.sh {start|stop|status} + verify-after-act"
    status: done
    note: "scripts/phone/cast-tv.sh complete w/ plug wake + player-state verify; live HA/TV run pending phone+plug"
  - item: "APP SURFACE (v1.1): /api/cast_start|cast_stop|cast_status on phoneapp.py"
    status: done
    note: "routes + handlers added, parse-checked; deploy pending"
  - item: "MANUAL/TONY STEPS: Shizuku install, wireless-debug start, DHCP reservation, TV plug"
    status: not-done
    note: "inherently manual — board request posted on the card"
  - item: "VERIFY: on-device h264 proof, LAN curl 200, play_media->TV, latency, clean stop, svc respawn"
    status: not-done
    note: "all require reachable phone + Shizuku + TV plug; ffmpeg/HLS half proven locally"
  - item: "Update ssot.apps.android-node.yml + ssot.apps.vcast.yml"
    status: done
    note: "both updated + YAML-validated; runbook docs/kb/phone-screen-cast.md added"
  - item: "Deploy via phone-node.yml deploy-stack"
    status: partial
    note: "playbook ships new files + sha/chmod/md5 loops updated + YAML ok; run blocked (phone unreachable, ansible --check guard)"

lessons:
  - "MagicOS 9 screenrecord has NO --output-format — segmented mp4 (--time-limit N) + ffmpeg -c copy remux with append_list+omit_endlist+independent_segments is the working live-HLS pattern; omit_endlist is what keeps the playlist LIVE across invocations."
  - "ffmpeg hls delete_segments does NOT reap .ts files dropped from the window across separate invocations — own the cleanup with a janitor (cast-hls.sh uses a python3 mtime sweep; toybox find -mmin is unreliable)."
  - "svc.sh require-path only gates SPAWNING — a running leaf is never re-checked, so flag-gated services must self-exit on flag loss (cast-hls.sh polls the flag; hls-serve.py has a flag_watcher thread)."
  - "Phone tailnet-alive + ssh-banner-timeout + phoneapp-dead = Termux UID frozen (CachedFreezerManager/FBE) — physical unlock is the only fix; no remote recovery exists."
  - "Chromecast is LAN-only — the cast URL must use the phone's LAN IP; serve it from a dedicated read-only bind that self-reports lan_ip via /healthz so DHCP drift is survivable until a router reservation lands."
