# Dispatch outcome — chaba-phone-adb-tcpip-persistence

## What was done

Ran the deliberate `adb reboot` test the card asked for and picked the
durable adb path. **Wireless debugging (TLS adb) is the answer** —
verified end-to-end live on 2026-12-23.

### Timeline (all +07)

- ~09:10 — pre-reboot state captured: TLS endpoint `100.92.65.6:35179`
  live on idc03 (`device`, authorized — MagicOS accepts the existing
  adbkey, **no `adb pair` code needed**), `adb_wifi_enabled=1`,
  `service.adb.tcp.port`/`persist.adb.tcp.port` empty,
  `ro.adb.secure=1`.
- ~09:11 — `adb reboot` issued over the TLS endpoint itself.
- ~09:12–09:39 — phone on wifi but **completely dark remotely**: no TLS
  port in 30000-50000 on LAN or tailnet IP, no Tailscale, no ssh, no
  :8000. Confirms adbd TLS is **unlock-gated** on MagicOS 9 (same FBE
  first-unlock floor as BOOT_COMPLETED/Tailscale/native-app FGS).
- ~09:39 — operator unlocked once (dispatch needs-input ask).
- 09:39:48 — tailnet back; TLS listener up on **new ephemeral port
  39493**.
- ~09:44 — `adb connect 100.92.65.6:39493` from idc03 → `device`;
  `adb_wifi_enabled` still **1** (toggle survived reboot — no
  re-toggle); widget thaw helper fired remotely → rc=0, stamp refreshed.
- **09:48:28 — watchdog self-healed**: `adb up via
  100.92.65.6:39493 - wake sequence`, EPFILE updated. ep!=none restored
  ~9 min after unlock with zero physical access.

### Candidate verdicts

1. **USB/`adb tcpip` + persist props — DEAD** on production MagicOS:
   `adb tcpip` only sets transient `service.adb.tcp.port`; shell uid
   can't write `persist.*`; `ro.adb.secure=1` blocks `adb root`. No
   userdebug path. Retired as a recovery step.
2. **Wireless debugging TLS — WINNER.** Survives reboot (toggle
   persists), needs no pairing on MagicOS, ephemeral port auto-found by
   watchdog v3.11's existing mDNS + 30000-50000 scan. Only caveat:
   unlock-gated — but that unlock is the unavoidable FBE floor anyway.
3. **Native chaba-phone app — not an adb path.** FGS is equally
   unlock-gated; app uid can't setprop. Already covers the
   Termux-dead/liveness layer via OPS-3032 heartbeat (watchdog v3.11).

### Done-when assessment

- "after a deliberate `adb reboot`, phone-watchdog regains an adb
  endpoint (ep!=none)" — **YES**, verified 09:48:28.
- "widget-thaw poke verified WITHOUT physical access" — **YES**, helper
  rc=0 + stamp refresh over TLS adb; the only physical step was the
  single mandatory unlock (documented hard floor, not a gap).
- Per-reboot manual step reduced from "unlock AND restore adb" to
  "unlock". Runbook updated in
  `docs/kb/android-honor-freezer-recovery.md`.

## Deliverables

- Decision record:
  `docs/ssot/jobs/infrastructure/2026-12-23-phone-adb-tcpip-persistence-decision.yml`
- Runbook section: `docs/kb/android-honor-freezer-recovery.md` →
  "Update 2026-12-23 — reboot survival: TLS adb is the durable endpoint"
- Commits on `dispatch/20261223-090832-found-2026-12-23-decision-doc-`
  (bc613f20c53 + follow-up).

## Known remainder (not this card)

- ssh :8022/:8000 were still down at close — Termux boot chain /
  open-once gap owned by `chaba-phone-hands-off-revival` (queued). The
  watchdog's guard pokes/escalation are the designed recovery for it.
- Watchdog posted one outage alert at 09:41 (ssh fail >1800s) —
  expected during the Termux-down window.

## How to verify

- idc03: `tail ~/.local/state/phone-watchdog.log` →
  `09:48:28 adb up via 100.92.65.6:39493`; `cat
  ~/.local/state/phone-watchdog.adb-endpoint` → `100.92.65.6:39493`.
- idc03: `~/platform-tools/adb devices` → `100.92.65.6:39493 device`.
- On phone via adb: `settings get global adb_wifi_enabled` → 1;
  `cat /sdcard/Android/media/com.termux/watchdog-thaw.stamp` → fresh.

spec_coverage:
  - item: "1. USB once: adb tcpip 5555 + investigate persist.adb.tcp.port settability"
    status: done
    note: "Dead end documented — ro.adb.secure=1, shell can't write persist.*, transient prop dies on reboot. Verified empty on-device."
  - item: "2. Android 11+ Wireless debugging (TLS adb): enable, adb pair once, watchdog discovers via port scan, verify survives reboot on MagicOS 9"
    status: done
    note: "Toggle already ON; no pair needed (existing adbkey authorized). Reboot test passed: port 39493 self-returned post-unlock, watchdog found it 09:48:28, adb_wifi_enabled still 1."
  - item: "3. Native chaba-phone app adb-independent recovery channel (only if 1/2 fail)"
    status: done
    note: "Not needed — path 2 works. App evaluated: FGS equally unlock-gated, can't setprop; its heartbeat/takeover role already lives in OPS-3032/v3.11."
  - item: "DONE WHEN: after deliberate adb reboot, watchdog regains ep!=none and widget-thaw poke verified WITHOUT physical access"
    status: done
    note: "ep=100.92.65.6:39493 at 09:48:28; widget helper rc=0 + stamp refresh over TLS adb. Sole physical step = mandatory FBE first unlock (hard floor, documented)."
  - item: "OR documented decision that manual adb tcpip 5555 per reboot is acceptable → write into phone runbook docs/kb/"
    status: done
    note: "Stronger outcome than the fallback: no manual adb step needed at all — TLS self-returns after unlock; runbook updated."

lessons:
  - "On MagicOS 9/FBE, EVERYTHING remote is unlock-gated: adbd TLS, Tailscale, Termux BOOT_COMPLETED, native-app FGS — a locked reboot is dark on every channel until first unlock; plan recovery around 'one unlock then self-heal'."
  - "Wireless debugging TLS needs NO adb pair on MagicOS — existing adbkey is accepted; only the ephemeral port changes per boot (seen 35179→39493)."
  - "adb mdns services does NOT cross tailnet (link-local multicast); port-scan 30000-50000 on the tailnet IP is the reliable discovery — watchdog's SCAN_EVERY=600 throttle means ep recovery lags unlock by up to ~10min."
  - "TLS adb listener binds the tailnet interface too but may take ~1min after unlock to appear; scan both LAN and tailnet IPs when debugging."
