# Dispatch outcome — phone-screen-to-tv-hls-cast-spec-gap (2027-01-01, tony-dell)

## What happened

Spec-gap remainder for `phone-screen-to-tv-hls-cast`. Re-probed the phone
live at ~01:45–02:00 +07: **still double-blocked, unchanged from the
20270101-004518 attempt ~1h earlier**:

1. **Termux frozen** — ssh :8022 accepts TCP but banner exchange times
   out; phoneapp :8000 dead. idc03 `phone-watchdog.service` still in
   `mode=guard`, `ssh=fail ep=none` every 10min tick (last tick 01:45,
   `app_hb_age` fluctuating = native app alive). Brief ssh recovery at
   00:20 ran start-all.sh but "phoneapp consumer proof FAIL" and it
   re-froze 66s later. `/cmd revive` re-fired this dispatch — same result
   as before (intents sent, no thaw; physical unlock still required).
2. **Off home LAN** — DebugServer :8001 (tailnet) reports
   `wifi_ip=172.20.10.3` — NAT'd non-home subnet, Chromecast
   (192.168.2.x) cannot reach it inbound even if unfrozen.

All 4 uncovered spec items require hands-on-phone state (Shizuku APK
install, wireless-debug start, phone awake on home wifi, TV plug) — none
are agent-automatable in this state. Deploy-stack needs ssh → dead.

## Changes in this dispatch (branch dispatch/25700101-014450-...)

While blocked, hardened `scripts/phone/cast-tv.sh` so the NEXT attempt
fails fast and diagnosably instead of burning the 90s playlist wait +
30s player poll on a doomed cast — this exact failure mode burned two
prior dispatches:

- **LAN pre-flight in `start`**: after ssh-ok, collects candidate phone
  IPv4s (DebugServer `wifi_ip` + on-device `ip -4 addr`) and fails fast
  unless one matches `CAST_LAN_PREFIX` (default `192.168.2.`). `--phone-only`
  downgrades to WARN (capture testing off-LAN is legitimate).
- **`status` DebugServer probe**: when ssh is dead, queries the native
  app's DebugServer :8001 (loopback+tailnet, survives Termux freezes)
  and prints live batt/wifi_ip/uptime — turns "UNREACHABLE" into
  actionable diagnostics. Token auto-read from
  `scripts/host/chaba-phone/phoneapp.py` (`PHONE_DEBUG_TOKEN` env
  override; graceful no-op when the repo file is absent).
- **`status` LAN verdict**: when ssh works, prints whether the phone is
  on the home LAN before anything else.
- **set -e fixes**: `stream_url` returns 1 on no-answer; three call
  sites (`start`, `status`, `url`) died silently under `set -e` before
  their fallback messages — added `|| true`.

Verified live on tony-dell: `cast-tv.sh status` now prints the full
DebugServer status block (batt 89%, wifi_ip=172.20.10.3, uptime 2d20h)
then exits 0; `cast-tv.sh start` fails fast with the frozen-Termux
hint; isolated harness confirms `phone_lan_ips` → `{172.20.10.3}` and
the prefix check correctly FAILs.

`docs/kb/phone-screen-cast.md` troubleshooting table updated (new
fail-fast row, status-probe note).

Also confirmed `ansible/playbooks/phone-node.yml deploy-stack` already
ships the complete cast file set (cast-hls.sh, hls-serve.py,
chaba-services.conf → ~/.chaba-services.conf, svc.sh, start-all.sh,
nest-*, opencode-proxy.sh, telemetry.py) with sha256-verify + flag-gated
inert leaves — nothing to fix there; it just needs a live ssh target.

## Card state

- Comm posted with findings; board request raised on this card
  (phone frozen + off-LAN — same blocker as parent's open request
  `phone-is-frozen-termux-cgroup-frozen-45m-8b87ff`).
- `needs-input.txt` written — session blocked pending Tony.
- Once phone is awake on 192.168.2.x, remaining work is mechanical:
  `phone-node.yml -e phone_action=deploy-stack` → `rish -c 'id -u'`
  (want 2000) → `cast-tv.sh start` → verify TV. cast-tv.sh now refuses
  to arm the pipeline at all while the phone is off-LAN.

spec_coverage:
  - item: "CAPTURE: Shizuku APK + rish shell-uid screenrecord on device"
    status: not-done
    note: "cannot install/verify — phone Termux frozen ~2h (ssh banner timeout), no adb endpoint; Shizuku APK install + wireless-debug start are Tony's manual steps. SSOT still lists Shizuku PENDING-BRINGUP"
  - item: "MANUAL/TONY STEPS: Shizuku install, wireless-debug start, DHCP reservation, TV plug"
    status: not-done
    note: "definitionally manual + unverifiable — phone unreachable. Live evidence: plug switch.plug_tv=off, phone wifi_ip=172.20.10.3 (no reservation possible while roamed)"
  - item: "VERIFY: on-device h264 proof, LAN curl 200, play_media->TV, latency, clean stop, svc respawn"
    status: not-done
    note: "blocked — no ssh, no capture, no HLS, Chromecast can't reach phone's current network. Partial: cast-tv.sh start/status paths re-verified live (fail-fast + DebugServer diagnostics work)"
  - item: "Deploy via phone-node.yml deploy-stack"
    status: not-done
    note: "blocked — deploy-stack delegates via idc03 ssh to phone :8022 (dead). Playbook verified complete: ships cast-hls.sh+hls-serve.py+.chaba-services.conf flag-gated inert; runs automatically once ssh is back"

lessons:
  - "cast-tv.sh stream_url() returns rc=1 on no-answer — under set -e every `x=$(stream_url)` call site died silently before its fallback message; always `|| true` command substitutions whose callee can legitimately fail"
  - "DebugServer :8001 status wifi_ip is the cheapest off-LAN detector — works through Termux freezes over tailnet; cast-tv.sh now uses it for the LAN pre-flight so a NAT'd phone (172.20.10.x hotspot) fails in ~2s instead of ~2min"
  - "phone-watchdog 'mode=guard ssh=fail ep=none' for >2h + DebugServer alive = deep CachedFreezerManager freeze only physical unlock fixes; /cmd revive is worth one shot, not retries"
  - "sshd :8022 TCP-accept-but-no-banner is the freeze signature — distinguish from tailnet-down by pinging DebugServer :8001 first"
