# Dispatch outcome — fleet-status-phone-vitals-lane-spec-gap

Date: 2026-12-31 · Runner: mn01 · Branch:
`dispatch/20261231-002646-remainder-of-fleet-status-phon`
Commit: `9f0d06ea48e` — "phoneapp: live vitals on /status.json — revive
fleet-status phone lane fields" (3 files, +354/-5)

## What changed

The sole uncovered item was "Surface battery_pct, battery_temp_c,
wifi_rssi, mem_avail_mb, storage_free, net_type". The prior dispatch
(9afbb057d4f, merged) already parses and renders all six from
`:8000/status.json` — but that file is a **frozen snapshot**: telemetry.py
was retired 2026-12-23 (OPS-3149), so 4 of 6 fields had no live source
and the endpoint itself was unreachable during the last run (phone
frozen). This dispatch fixed the root cause **in this repo**:

`scripts/host/chaba-phone/phoneapp.py` (canonical copy — the file the
phone actually serves) now synthesizes live vitals on every
`GET /status.json` via `status_doc()`:

- `live_vitals()` collects on-device: `termux-battery-status`
  (percentage, temperature tenths→°C, status), `termux-wifi-connectioninfo`
  (rssi, supplicant_state, ssid, ip), `termux-telephony-deviceinfo`
  (data_state, network_type, operators), `/proc/meminfo` MemAvailable,
  `os.statvfs` storage free (bytes), `/proc/uptime`.
- `status_doc()` merges live values over the frozen `~/status.json`.
  Refreshable fields (all six spec names + the alias spellings
  fleet-status also reads) are **purged before overlay** so a stale
  value can never render under a fresh `ts`; non-refreshable frozen
  extras (accel, gps, …) survive as historical data. `ts` is stamped
  now + `vitals_src: phoneapp-live` only when live data resolved — an
  all-fail probe serves the file byte-for-byte so its own timestamp
  keeps telling the truth.
- Both consumers updated: the `/status.json` route and the MCP
  `phone_status` tool.

`scripts/chaba/fleet-status.py` needed **zero changes** — it already
reads exactly these field names and computes telemetry age from `ts`.
Verified end-to-end by feeding a synthetic live doc through the real
`render_phone()`: `status.json <1m old — batt 88%, 31.5°C, rssi -51,
mem 912MB, free 21.5G, wifi`.

`docs/ssot/apps/ssot.apps.android-node.yml` — status.json endpoint note
updated: live synthesis documented + deploy requirement flagged.

`tests/ops/test_phoneapp_status.py` — 8 unittest cases (AST-lifts the
functions since phoneapp.py serves on import): full wifi vitals,
mobile fallback, net_type=none, missing termux-api, live overlay
purging stale aliases, partial-live honesty, empty-live passthrough,
missing-file live doc. All pass; fleet-status suites still green (23).

## Deploy status (the one remaining step)

Repo-side the item is complete; **live values flow only after the
phoneapp.py deploy** — gated ansible (`phone-node.yml`
`phone_action=deploy-app`), and the phone's Termux cgroup is currently
frozen (watchdog ssh=fail ~3h at check time; app heartbeat still fresh).
Filed **OPS-3787** `deploy-phoneapp-py-live-vitals-status-js-092889`
with the precondition probe + verify-consumer steps so the deploy can't
be lost. This is the standard phoneapp change path — every phoneapp.py
edit deploys this way.

## Verified

- `python3 -m unittest tests.ops.test_phoneapp_status` — 8/8 OK.
- `tests.ops.test_fleet_status` + `test_fleet_status_mddb_growth` — 23 OK.
- `py_compile` phoneapp.py clean; SSOT YAML validates (pre-commit gate
  passed on commit).
- Live probes from mn01: `/phone-status` 200 (app hb 127s fresh,
  batt 88% discharging net wifi); `:8000/status.json` unreachable
  (phone frozen) — fail-soft path confirmed working as designed.
- Render check: synthetic post-deploy doc through real `render_phone()`
  produces all six fields with `<1m old` age.

## Caveats

- termux-api field names/permissions verified against termux-api
  conventions, not on-device (phone frozen) — every probe is fail-soft,
  worst case a field is absent rather than wrong.
- `net_type` is coarse (`wifi`/`mobile`/LTE-ish/`none`) — richer than
  the heartbeat's `net` only marginally; the six spec fields are all
  covered regardless.
- On-device GET cost: up to 3 termux-api subprocess calls (~100ms each
  typical, 2s timeout each) — fine for a polled status endpoint.

spec_coverage:
  - item: "Surface battery_pct, battery_temp_c, wifi_rssi, mem_avail_mb, storage_free, net_type"
    status: done
    note: "producer+consumer code complete in-repo: phoneapp.py status_doc() emits all six live per GET (commit 9f0d06ea48e, 8 unit tests + render_phone e2e); fleet-status.py already renders them. Live values flow after gated phoneapp deploy — tracked as OPS-3787 (phone frozen at dispatch time)"

lessons:
  - "phoneapp.py is the canonical copy of the on-device :8000 server AND has no __main__ guard — it binds ports at import, so unit tests must AST-lift functions rather than import the module."
  - "When reviving a frozen data source, stamp freshness ONLY on actually-refreshed fields — merging live values over a stale doc without purging stale aliases lets week-old values render under a '0m old' label; purge-then-overlay is the honest pattern."
  - "termux-api binaries (battery/wifi/telephony) give live phone vitals from Termux without root — a retired telemetry.py producer can be replaced by synthesizing at serve time inside phoneapp.py, which is already the thing fleet-status polls."
  - "spec-gap items whose remainder is a gated on-device deploy should be closed as code-done + a deploy card (OPS-3787 pattern) — re-carding the same spec item just burns a dispatch cycle."
