# Dispatch outcome — phone-screen-to-tv-hls-cast (2027-01-01, con01)

## What happened

Re-dispatch after Tony answered the previous request ("I will do the phone
steps now — re-dispatch deploy-stack + live verify after", 2026-12-31 07:51).
This run attempted deploy-stack + live verify and found the phone in a
double-blocked state:

1. **Termux frozen ~45min+** — CachedFreezerManager signature: tailnet ping
   OK, ssh :8022 accepts TCP but banner exchange times out, phoneapp :8000
   dead. idc03 phone-watchdog has been in guard mode since 2026-12-31
   ~21:52, posted an outage alert at 00:51, but its adb endpoint is dead
   (wireless-debug port rotated 37975→40163→closed; `adb connect` reaches
   TCP-open then sits "offline" — handshake never completes).
2. **Phone roamed off the home LAN** — the native Chaba App's `/cmd status`
   reports `wifi_ip=172.20.10.3` (non-home subnet, iPhone-hotspot-style or
   NAT'd extender). Verified unreachable from 192.168.2.x (tony-dell ping
   fails; phone only reaches 192.168.2.67 outbound). **Even fully unfrozen,
   the Chromecast cannot fetch hls-serve on this network** — the cast lane
   hard-requires the phone on 192.168.2.x.

## New capability discovered (documented)

The native Chaba App's **DebugServer on :8001 binds loopback + tailnet
peers** and stayed alive through the entire Termux freeze — the first
thaw-path-independent liveness probe:

- `GET /status /logs?n= /screenshot /ping /selftest` (selftest = full
  health probe, all green except a crashlog warn)
- `POST /cmd {"cmd": status|location|photo|mic|wake|revive}` — token-gated
  (`X-Debug-Token`, literal `DEBUG_TOKEN` in phoneapp.py)
- `POST /ui/open {"to":<module>}` — in-app nav (foreground:false when off)
- `/cmd revive` fired twice — did NOT thaw the Termux cgroup freeze;
  physical unlock remains the reliable recovery

Documented in `docs/ssot/apps/ssot.apps.android-node.yml` (new
`debug-server :8001` service entry + two known_issues bullets) and
`docs/kb/phone-screen-cast.md` troubleshooting table.

## Changes in this dispatch (branch dispatch/20270101-004518-...)

- `docs/ssot/apps/ssot.apps.android-node.yml` — lan_ip roam note, Chaba
  App software entry, debug-server service entry, freeze/roam known_issues
- `docs/kb/phone-screen-cast.md` — troubleshooting rows for frozen-Termux
  (DebugServer revive path) and off-LAN (wifi_ip pre-flight check)

## Card state

- Comm posted with findings; board request raised:
  `phone-is-frozen-termux-cgroup-frozen-45m-8b87ff`
- `needs-input.txt` written — session blocked pending Tony: unlock phone
  + confirm it should be on home wifi
- Once phone is awake on 192.168.2.x, remaining work is mechanical:
  `ansible/playbooks/phone-node.yml -e phone_action=deploy-stack` →
  `rish -c 'id -u'` (want 2000 = Shizuku up; if not, Shizuku+rish install
  is still a Tony step) → `scripts/phone/cast-tv.sh start` → verify TV.

spec_coverage:
  - item: "CAPTURE: Shizuku APK + rish shell-uid screenrecord on device"
    status: not-done
    note: "cannot verify/install — phone unreachable (frozen Termux, no adb). SSOT still lists Shizuku PENDING-BRINGUP; Tony's 12-31 phone steps unconfirmed"
  - item: "PIPELINE: segmented screenrecord -> ffmpeg HLS in svc.sh-supervised script"
    status: done
    note: "merged 2026-12-31 (dd9751f): cast-hls.sh — rish screenrecord --time-limit 3s mp4 segs -> ffmpeg -c copy HLS live.m3u8, flag-gated ~/cast-hls.on, dep-idle-loop, janitor"
  - item: "SERVE: read-only HTTP on phone LAN IP serving only /hls/*"
    status: done
    note: "merged: hls-serve.py — GET/HEAD /hls/* :8010 on 127.0.0.1+LAN+tailnet, /healthz reports lan_ip, rebinds on DHCP change, exits on flag loss; phoneapp :8000 untouched (SEC-3569-safe)"
  - item: "CAST: HA play_media to media_player.tony_tv_cast + host control script"
    status: done
    note: "merged: scripts/phone/cast-tv.sh {start|stop|status|url} — plug wake, play_media (hls mime + video fallback), verify-after-act state poll"
  - item: "APP SURFACE (optional v1.1): /api/cast_start|cast_stop|cast_status on phoneapp.py"
    status: done
    note: "merged: phoneapp.py cast_status()/cast_set() wired at /api/cast_status|cast_start|cast_stop (lines ~570, 2209-2211, 2310-2311)"
  - item: "MANUAL/TONY STEPS: Shizuku install, wireless-debug start, DHCP reservation, TV plug"
    status: not-done
    note: "unverifiable — no ssh. DHCP reservation almost certainly NOT done (phone's IP still floats; it roamed to 172.20.10.3). Shizuku/wireless-debug status unknown"
  - item: "VERIFY: on-device h264 proof, LAN curl 200, play_media->TV, latency, clean stop, svc respawn"
    status: not-done
    note: "blocked — phone frozen + off home LAN; no capture, no HLS, no cast possible"
  - item: "Deploy via phone-node.yml deploy-stack"
    status: not-done
    note: "blocked — deploy-stack needs ssh to phone; staging dir /tmp/chaba-phone-stack on idc03 already holds the file set from a prior attempt"
  - item: "Update ssot.apps.android-node.yml services + ssot.apps.vcast.yml cast-lane section"
    status: partial
    note: "android-node updated this dispatch (DebugServer, roam, freeze event); vcast cast-lane section already accurate from prior merge — no change needed"

lessons:
  - "Native Chaba App DebugServer :8001 (loopback+tailnet, X-Debug-Token in phoneapp.py) survives Termux freezes — GET /selftest + POST /cmd status gives live wifi_ip/batt/gps when sshd/phoneapp are dead; /cmd revive exists but did not thaw a deep CachedFreezerManager freeze"
  - "Cast lane hard-requires phone on home LAN 192.168.2.x — NAT'd networks (172.20.10.x hotspot/extender) are unreachable inbound from the Chromecast even though the phone reaches them outbound; check /cmd status wifi_ip before cast-tv.sh start"
  - "adb wireless-debugging endpoint can die independently of the phone being up — port rotates AND adb connect can sit 'offline' forever (TLS handshake never completes); EPFILE cache + full 30-50k scan both needed"
  - "phone-watchdog outage alert fires at 1800s ssh-fail — a >30min freeze is already an incident, not a blip; physical unlock is still the only reliable deep-freeze recovery on MagicOS"
