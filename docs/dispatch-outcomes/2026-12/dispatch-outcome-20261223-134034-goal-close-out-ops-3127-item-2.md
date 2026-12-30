# Dispatch outcome — chaba-phone-telemetry-residual-port-or-descope (OPS-3149 / OPS-3127 item 2)

Date: 2026-12-23 · Runner: con01 (attempt 1) · Card: `chaba-phone-telemetry-residual-port-or-descope`
Result: **DONE** — telemetry.py retired on phone, residual fields explicitly
 descoped (no consumers), MDDB device-state updated. Trail:
`docs/ssot/jobs/infrastructure/2026-12-23-chaba-phone-telemetry-retire.yml`.

## What changed

- **Consumer sweep (step 1)** — repo + idc03 + tony-dell + tony-omen +
  phone on-device + MDDB: `~/telemetry.jsonl` has NO remote consumer;
  its only reader is on-phone `nest-agent.py last_gps()` (feeds
  `phone-cmd status` + garnish in the 15-min `/job honor-x5d` heartbeat
  note). `~/status.json` is served by phoneapp `/status.json`; its sole
  automated consumer is phone-watchdog `phoneapp_ok` — an HTTP-200
  liveness probe that never parses vitals. No grafana/prometheus; MDDB
  `device-telemetry` (:11026) is host beacons only (phone not enrolled);
  ada-cms-pages has no phone-vitals reports; nest Outbox `telemetry-batch`
  kind exists but is never enqueued. Findings posted to card comms.
- **Descope (step 3)** — batt_temp_c, wifi_ssid/ip/rssi detail, net_ip,
  data_state, tel_operator, sim_operator, mem_avail_mb, storage_free,
  accel[3], light_lux, orientation, 10-min gps: no consumer as of
  2026-12-23 → descoped (comms note posted). gps is covered better by
  LocationTracker (3 min/50 m → /job); batt/net/uptime by
  HeartbeatAgent→/phone-heartbeat + nest-agent /job 15 min +
  DeviceOps.status on-demand. Re-add path (~3-line HeartbeatAgent.kt
  statfs) documented in device-state.
- **Retire (step 4)** — on honor-phone via tony-dell ssh:
  - backups: `~/start-all.sh.pre-telemetry-retire-20261223`,
    `~/nest-agent.py.pre-telemetry-retire-20261223`
  - `~/nest-agent.py` patched: `("telemetry.py",…)` removed from heal()
    SERVICES (else it would call start-all.sh every 60 s forever
    reporting a dead service); `last_gps()` returns (None,None) once
    telemetry.jsonl mtime >1h. py_compile OK; child restarted via svc.sh
    respawn, heartbeat → /job 200 after patch.
  - `~/start-all.sh`: `sup telemetry` line removed (phoneapp,
    dcim-sync, nest-agent + direct sshd remain).
  - Kill order per svc.sh respawn semantics: wrapper pid 23862 first,
    then child pid 23867. Verified zero telemetry procs after >75 s
    (covers 30 s respawn cap + 60 s heal tick). 3 svc wrappers remain.
  - `~/telemetry.py`, `~/telemetry.jsonl`, `~/status.json` left in place
    as frozen history (forensic value — the JSONL gap diagnosed the
    2026-12-22 FBE outage); phoneapp `/status.json` still 200s with the
    last snapshot so the watchdog probe stays green.
- **MDDB `chaba-phone/device-state` updated** (POST /v1/add :11023 →
  200): supervisor service list, offload-table row → DONE/RETIRED,
  end-state vitals channels, history line.

## Discovery worth flagging

`/phone-heartbeat` did not exist on board-api until today — app beats
had been 404ing since the v0.7 install (journal-verified on idc03).
The endpoint merged to origin/master 14:14 via
dispatch/20261223-085916 (chaba-app-v0-2); the deployed board-api pulled
it ~14:3x. Verified live: POST → `{"ok":true}`, `GET /phone-status`
shows the `app{}` section and watchdog `app_heartbeat_age_s`. Native
heartbeat path is now real end-to-end — this was the load-bearing
assumption behind "native coverage already live" in the spec.

## Verified

- Phone: 3 svc.sh wrappers (phoneapp, dcim-sync, nest-agent), zero
  telemetry.py procs post-heal-window; nest-agent heartbeat → /job 200.
- `start-all.sh` diff = exactly one line removed; backups on phone.
- board-api `/phone-heartbeat` 200 + `/phone-status` app section live.
- MDDB device-state revision posted (updated_by stamped).

## Not verified / caveats

- The phone's own next real beat overwriting the dispatch probe record
  (`device:"con01-probe"` in phone-app-heartbeat.json) — pipeline proven,
  cadence 5 min; harmless either way.
- `/status.json` is now a frozen snapshot — documented in device-state;
  phoneapp.py left untouched (out of scope, consumers don't parse it).
- nest-agent.py exists only on the phone (not in chaba repo) — the
  patch lives on-device + backup; if the file is ever re-provisioned
  from scratch the SERVICES/last_gps edits must be re-applied.

spec_coverage:
  - item: "1. Final consumer sweep — grep chaba repo + idc03/dell/omen for telemetry.jsonl, phone status.json consumers, dashboards/grafana/alerts (incl. nest Outbox, ada-cms-pages). Record findings in card comms."
    status: done
    note: "sweep covered repo+3 hosts+phone+MDDB cms/device-telemetry; findings + descope posted to card comms"
  - item: "2. If a consumer exists for a missing field, add it to HeartbeatAgent payload or periodic /job note"
    status: done
    note: "no consumer found for any missing field — branch not triggered; nest-agent /job heartbeat already carries batt%/wifi/rssi/last-gps every 15min"
  - item: "3. If NO consumer: descope explicitly — comms note 'fields X,Y,Z descoped: no consumer as of 2026-12-23' and proceed to retire"
    status: done
    note: "descope comms posted listing all residual fields; proceeded to retire"
  - item: "4. Retire: kill telemetry svc wrapper+child (wrapper FIRST, explicit pid), remove sup telemetry from ~/start-all.sh (backup first), verify no respawn, update MDDB chaba-phone/device-state offload table + history"
    status: done
    note: "wrapper 23862 then child 23867 killed; sup line removed (backup on phone); zero procs after heal window; nest-agent.py patched so heal() doesn't chase it; MDDB updated 200"
  - item: "DONE WHEN: telemetry.py unsupervised on phone AND (fields ported OR descope note in comms) AND device-state updated"
    status: done
    note: "all three legs verified live on-device + MDDB"
  - item: "COORDINATION: read MDDB device-state + OPS-3127 comms; claim before hands-on; app changes sequenced after unmerged dispatch branches"
    status: done
    note: "device-state + parent-card comms read; claimed by this session; zero app-repo writes needed (descope path) so sequencing constraint moot"

lessons:
  - "Retiring a svc.sh service also means patching nest-agent.py heal() SERVICES on the phone — it pgrep-checks leaf services every 60s and calls start-all.sh for 'dead' ones; without the edit you get infinite restart-chatter in nest-agent.log."
  - "pgrep -f self-match strikes again through TWO ssh hops: the remote bash -c cmdline contains ~/telemetry.jsonl so pgrep 'telemetr[y]' matched the probe itself — verify by inspecting the matched cmdline, not just the count."
  - "/phone-heartbeat was merged to origin/master but board-api only picks it up when the idc03 served checkout pulls (kanban-commit cadence) — 'merged' != 'live'; probe the endpoint before assuming coverage."
  - "chaba-phone nest-agent.py/telemetry.py live ONLY on the phone (not in the chaba repo) — on-device patches need on-device backups; a re-provisioned phone loses them."
  - "MDDB /v1/get needs lang:'en' explicitly ({'error':'missing fields'} otherwise); /v1/add meta values are arrays of strings."
