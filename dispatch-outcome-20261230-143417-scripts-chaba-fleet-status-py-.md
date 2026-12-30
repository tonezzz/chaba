# Dispatch outcome — fleet-status-phone-vitals-lane

Date: 2026-12-30 · Runner: con01 (attempt 2; attempt 1 died on the fleet
devin concurrency gate before starting) · Branch:
`dispatch/20261230-143417-scripts-chaba-fleet-status-py-`
Commit: `9afbb057d4f` — "fleet-status: chaba-phone vitals lane via
status.json + /phone-status" (2 files, +267/-6)

## What changed

`scripts/chaba/fleet-status.py` — new fail-soft **phone lane** rendered
as a single `- phone chaba-phone:` line directly under the host-vitals
table (before the mddb line). Two parallel HTTP probes, ~8–15s budgets,
every failure degrades to text — same contract as VITALS_HOSTS:

1. `GET http://100.92.65.6:8000/status.json` (spec endpoint,
   `PHONE_STATUS_URL` env-overridable) — parses battery_pct,
   battery_temp_c, wifi_rssi, mem_avail_mb, storage_free, net_type and
   computes **telemetry age** from any ts-like field (epoch s/ms or
   ISO, top-level or one dict deep — telemetry.py is on-device only so
   the parser is deliberately shape-tolerant).
2. `GET {board-api}/phone-status` — the **live** channel: `app{}` =
   Chaba App /phone-heartbeat (5 min: battery_pct, battery_status, net,
   ws_state, uptime_s, age_s, stale) and `watchdog{}` freeze state
   (ssh fail age, outage_active, locked) rendered only when degraded.

Unreachable/stale is data, never a crash; the phone contributes to the
`got` source-group count only when a probe returns a real payload.
Verified live on con01 while the phone was genuinely frozen
(watchdog ssh=fail ~33m, CachedFreezerManager blackhole):

    - phone chaba-phone: app hb 2m ago batt 100% discharging net wifi
      ws ready up 8h4m · status.json unreachable (URLError: ... timed
      out) · watchdog: ssh fail 33m, outage

Synthetic-doc tests covered the other branches: frozen-but-reachable
snapshot (`status.json 7.2d old — batt 87%, 38.4°C, rssi -51, mem
912MB, free 12.3G, wifi`), fresh telemetry (4m old), and total
unreachable.

`docs/ssot/apps/ssot.apps.android-node.yml` — corrected stale SSOT:
telemetry.py marked RETIRED 2026-12-23 (OPS-3149), `/status.json`
documented as a frozen snapshot still served by phoneapp.py, and a
`live_vitals` pointer added to the real channel (/phone-heartbeat →
/phone-status).

## Key finding (spec premise vs reality)

The spec assumed `:8000/status.json` carries live vitals. It does not:
**telemetry.py was retired on the phone 2026-12-23** (card
`chaba-phone-telemetry-residual-port-or-descope`, trail
`docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-telemetry-retire.yml`).
The file is a frozen snapshot — every spec field exists only as
week-old data, and the phone was frozen during this run so even that
was unreachable. Rather than render permanently-stale vitals as if
live, the lane surfaces both: status.json **with explicit telemetry
age** (the age IS the signal) plus the live app-heartbeat vitals that
actually exist today. If telemetry ever revives, the same line shows
fresh fields with a small age — no code change needed.

## Verified

- `python3 scripts/chaba/fleet-status.py --check` on con01 — phone line
  renders in the degraded (frozen phone) state; full snapshot still
  writes, exit 0.
- Unit-level render tests for reachable-stale, reachable-fresh, and
  unreachable paths (synthetic docs through `render_phone`).
- `py_compile` clean; SSOT YAML parses.

## Caveats / not done

- The exact timestamp key inside status.json is unverified (phone
  frozen; telemetry.py has no canonical copy in-repo). Parser accepts
  ts/at/timestamp/time/updated/date as epoch-s or ISO at top level or
  one dict deep; if none exists the line shows `status.json ? old`.
  Harmless — worst case is an unknown age on an already-frozen file.
- `storage_free` units are device-defined and unverifiable while
  frozen; renderer auto-scales bytes/MB/GB-ish magnitudes and passes
  strings through.
- spec_coverage below declares the status.json-field items `partial`:
  the fields are surfaced but as explicitly-aged stale data because
  the producer was retired upstream — flagged here and in card comms
  rather than silently marking done.

spec_coverage:
  - item: "Add a separate phone lane probing http://100.92.65.6:8000/status.json, fail-soft like VITALS_HOSTS"
    status: done
    note: "collect_phone() + render_phone() in fleet-status.py; verified unreachable path live (phone frozen) and reachable paths via synthetic docs"
  - item: "Surface battery_pct, battery_temp_c, wifi_rssi, mem_avail_mb, storage_free, net_type"
    status: partial
    note: "all six parsed and rendered — BUT status.json is a frozen snapshot (telemetry.py retired 2026-12-23, OPS-3149); values render with explicit telemetry age, live battery/net come from /phone-status app{} instead"
  - item: "Surface telemetry age"
    status: done
    note: "tel_age_h computed from ts-like fields (epoch/ISO, nested-tolerant); rendered as 'status.json 7.2d old' / '? old'"
  - item: "Treat unreachable/stale telemetry as data, never a crash"
    status: done
    note: "all probes wrapped; verified live — frozen phone renders 'unreachable' + watchdog clause, exit 0"
  - item: "Observability not alerting (watchdog owns freeze recovery)"
    status: done
    note: "phone line is informational only — kept out of vitals crit/warn/down counts and the heartbeat pulse; watchdog state shown only when degraded"
  - item: "Canonical phone SSOT: docs/ssot/apps/ssot.apps.android-node.yml"
    status: done
    note: "read + corrected: telemetry.py/status.json marked RETIRED/frozen, live_vitals pointer added"

lessons:
  - "ssot.apps.android-node.yml service list drifts from on-device reality — telemetry.py was retired by the 2026-12-23 card but the SSOT still listed it live until this fix; verify 'canonical' docs against the retire trail before speccing against them."
  - "phoneapp :8000/status.json is a static file serve (no Last-Modified) — telemetry age must come from a field inside the JSON; when the producer is retired the file freezes silently and only its embedded timestamp reveals it."
  - "Live phone vitals today = board-api /phone-status app{} (5-min HeartbeatAgent beat) — survives Termux freezes because the app FGS owns it; heartbeat fresh while ssh/phoneapp are blackholed is the expected split, not an anomaly."
