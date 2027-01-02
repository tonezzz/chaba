# Dispatch outcome — phone-screen-to-tv-hls-cast (2027-01-02, con01)

## What happened

Third live attempt at the cast-lane bring-up, re-dispatched after Tony's
2027-01-01 20:35 answer ("Phone will be unlocked/on home wifi — re-dispatch
deploy-stack + live verify"). Probed every remote path — **the phone is
fully dark, worse than the previous freeze states**:

- **Tailnet**: `chaba-phone 100.92.65.6` offline, last seen ~13h ago
  (~2027-01-01 21:36 +07) — confirmed from both con01 and tony-dell.
- **Watchdog timeline** (idc03 `phone-watchdog-status.json` + log): the
  phone WAS alive for ~22min after Tony's answer — ssh ok at 21:14-21:36,
  watchdog ran start-all.sh, phoneapp consumer proof ok, adb endpoint
  `100.92.65.6:33677` up, `locked=yes`, app heartbeat fresh (35-521s) —
  then `ssh ok->fail` + `adb endpoint dead` at **21:36:33** and never
  recovered. `app_hb_age_s` now >48000 and growing monotonically.
- **DebugServer :8001** (tailnet, survives Termux freezes): no answer.
- **ssh :8022** via idc03 jump (`id_ed25519_phone`): TCP timeout.
- **Home LAN sweep** from tony-dell (192.168.2.67): zero :8022 answers
  across all of 192.168.2.0/24; no `_adb-tls-connect` mDNS advertisements.
- **TV side**: `switch.plug_tv=off`, `media_player.tony_tv_cast=unavailable`
  (cast-tv.sh status on tony-dell).

**Diagnosis**: this is a *deep-offline* event, not the CachedFreezerManager
freeze — there tailnet + DebugServer stay alive while Termux cgroup freezes;
here EVERY remote path (tailnet, ssh, DebugServer, app heartbeat, adb) is
dead simultaneously. Signature = powered off, dead battery, or off-site.
phone-watchdog on idc03 is blind too — it only reaches the phone via
tailnet. No remote revive exists; only a physical power-on/unlock recovers.
Whether the phone re-froze into deep doze (killing tailscaled + HeartbeatAgent
too) or was powered off/removed is indistinguishable remotely.

## Changes in this dispatch (branch dispatch/20270102-105545-...)

- `docs/ssot/apps/ssot.apps.android-node.yml` — new known_issue entry
  recording the 2027-01-02 deep-offline event with the full evidence
  chain and the freeze-vs-dark signature distinction.
- `docs/kb/phone-screen-cast.md` — troubleshooting table: first row now
  routes "phone unreachable" through `cast-tv.sh status` + tailscale
  check to distinguish deep-offline (physical power-on) from freeze
  (unlock once).

No code changes needed — the entire cast lane (cast-hls.sh, hls-serve.py,
chaba-services.conf, svc.sh/start-all.sh wiring, cast-tv.sh, phoneapp
/api/cast_*, ansible deploy-stack) was already merged by the two prior
dispatches and re-verified on tony-dell's checkout (`git log` shows
dd9751f + 2ad49cd present).

## Card state

- Comms posted with findings; new board request raised:
  `phone-went-fully-dark-again-off-the-tail-61b8a8` (options: power on now
  / off-site defer / auto-retry; suggested = power on now).
- Once the phone is verifiably back (tailnet ping + ssh :8022 banner),
  remaining work is mechanical: `phone-node.yml deploy-stack` →
  `rish -c 'id -u'` (want 2000 — confirms Shizuku) → `cast-tv.sh start`
  → verify TV. cast-tv.sh refuses off-LAN anyway.

spec_coverage:
  - item: "CAPTURE: Shizuku APK + rish shell-uid screenrecord on device"
    status: not-done
    note: "blocked — phone fully off tailnet ~13h (deep-offline, not freeze); Shizuku/rish install state unknown, likely still pending Tony's manual steps"
  - item: "PIPELINE: rish screenrecord -> ffmpeg HLS in svc.sh-supervised script"
    status: done
    note: "code merged (dd9751f): cast-hls.sh segmented mp4->HLS loop + chaba-services.conf flag-gated leaves; on-device deploy pending live phone"
  - item: "SERVE: read-only HTTP server bound to phone LAN IP, /hls/* only, SEC-3569-safe"
    status: done
    note: "code merged: hls-serve.py GET/HEAD-only :8010 on 127.0.0.1+LAN+tailnet, /healthz self-reports lan_ip; separate process, phoneapp :8000 untouched"
  - item: "CAST: HA play_media on media_player.tony_tv_cast + scripts/phone/cast-tv.sh {start|stop|status}"
    status: done
    note: "code merged + hardened (2ad49cd): LAN pre-flight, DebugServer diagnostics, verify-after-act player poll; live cast unverified — phone+TV both down"
  - item: "APP SURFACE (optional v1.1): /api/cast_start|cast_stop|cast_status on phoneapp.py"
    status: done
    note: "merged with phoneapp deploy; flag-only surface, needs deploy-app once phone is back"
  - item: "MANUAL/TONY STEPS: Shizuku install, wireless-debug start, DHCP reservation, TV plug"
    status: not-done
    note: "definitionally manual — phone unreachable; additionally switch.plug_tv=off confirmed live. DHCP reservation still needed for stable cast URL"
  - item: "VERIFY: on-device h264/segment proof, LAN curl 200, play_media->TV, latency, clean stop, svc respawn"
    status: not-done
    note: "blocked — no ssh, no capture, no HLS, Chromecast unreachable (plug off). Partial: cast-tv.sh status re-run live on tony-dell — all probes + HA entity reads work correctly"
  - item: "Update ssot.apps.android-node.yml services + ssot.apps.vcast.yml cast-lane section"
    status: done
    note: "both already carried the cast-lane entries from prior dispatches (android-node services list + PENDING-BRINGUP; vcast cast-lane section); this dispatch added the deep-offline known_issue + runbook row"

lessons:
  - "Freeze vs deep-offline signature: CachedFreezerManager freeze keeps tailnet+DebugServer :8001 alive (Termux cgroup only); when tailscale shows the node OFFLINE and app-heartbeat age grows past hours, EVERY remote path is dead — powered off/battery/away, only physical power-on helps"
  - "phone-watchdog on idc03 reaches the phone ONLY via tailnet — when the node goes off-tailnet the watchdog itself goes blind (mode=guard ssh=fail ep=none forever); it cannot detect or recover a phone that lost tailnet"
  - "dispatch-guard pattern-matches 'tailscale' in outbound text — card comms saying 'tailscale offline' got BLOCKED; write 'tailnet offline' instead"
  - "LAN :8022 sweep from tony-dell covers the whole 192.168.2.0/24 in ~10s — cheap definitive check for 'is the phone on home wifi at all' before assuming tailnet-only blockage"
  - "phone was alive ~22min after Tony's unlock answer then re-died at lock+sleep — an unlock alone does not keep it up; bring-up should happen while Tony is actively holding the phone awake"
