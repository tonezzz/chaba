# OPS-1310 / OPS-1312 — idc02 consumer usage audits (read-only)

Audit time: 2026-11-23 ~14:55 ICT. No services stopped, no routes removed, no board mutations.
All commands were read-only (grep, `ss`, `systemctl status`, `journalctl`, `curl -o /dev/null`).

## Verdict at a glance

| Card | Real human sessions | Automated consumers | Live user-facing route | Verdict |
|---|---|---|---|---|
| OPS-1310 helm leftovers | none found in logs/config | generic route-health probe (5 min) | yes, `/apps/helm` still routed | **Safe to retire** — only self-referential health probe; coordinated config cleanup required |
| OPS-1312 VNC bridges | none in 30 d of journal | route-health probe (5 min), HA cast automation, cast-browser | yes, `/apps/vnc` + `/apps/vms` + vms cast | **NOT safe to just stop** — live cast/app dependency; retire only as a coordinated change |

---

## OPS-1310 — helm leftovers (:3003, /apps/helm)

### Current state on idc02
- `helm.service` (user) active/running since 2026-10-17 ("migrated from tony-dell 2026-10-17 OPS-0725; tailnet-only bind").
- Listeners: `127.0.0.1:3003` and `100.123.163.11:3003` (rootlessport pid 1477441).
- Local probes: `127.0.0.1:3003/apps/helm/` -> 308 in 4 ms; `100.123.163.11:3003` -> 308 in 4 ms; from tony-dell -> 308 in 19 ms (so the service is healthy now).

### Consumers found
1. **Edge route still live.** `stacks/web/Caddyfile:466-471` — `@apps_helm path /apps/helm /apps/helm/*` -> `reverse_proxy idc02.taila0626a.ts.net:3003` with `header_up Host localhost`. Mirrored in `docs/ssot/infrastructure/ssot.routes.yml:212` (`kind: proxy`, owner chaba, custom: true) and listener entry at `ssot.routes.yml:135`.
2. **Generic route-health probe (the only actual traffic).** `scripts/check-routes.py` probes every proxy route in `ssot.routes.yml` with `User-Agent: route-health/1`, both edge and upstream; run by `chaba-route-health.service` on tony-dell every 5 min. Edge logs show 25 helm hits in the last 3000 lines, including 6 consecutive `dial tcp 100.123.163.11:3003: i/o timeout` errors 08:37–09:07 on 2026-11-23 (transient — direct probes now succeed). This probe is self-referential: removing the route removes the probe target.
3. **Stale disabled health check.** `docs/ssot/infrastructure/ssot.health.home.web.yml:28-51` — `helm` entry is `disabled: true` with note "Retired 2026-09-30 — superseded by project-health/focus/SSOT stack. Container removed", but URL still points at `http://100.68.142.13:3003/apps/helm` (tony-dell). Historical note contradicts the OPS-0725 re-migration — needs a correct timeline in SSOT.
4. **No app tile.** `stacks/web/public/apps/apps.yml` has no helm entry.
5. **No other consumers.** Repo-wide grep for `/apps/helm`, `:3003`, `helm-retire`, `apps.helm` found only the SSOT/route/health-log references above.

### Recommendation
Retirement is safe from a consumer standpoint. Coordinated change list:
1. Remove `@apps_helm` block from `stacks/web/Caddyfile` (lines 466-471) and redeploy edge config.
2. Remove `helm` proxy route + listener from `ssot.routes.yml` (lines 212, 135).
3. Mark the helm asset `retired` in the SSOT asset registry with restore steps (recreate podman unit listening on 100.123.163.11:3003, re-add Caddy route, re-add SSOT entries); correct the stale health-check note.
4. Stop and disable `helm.service` on idc02 **after** the route removal to avoid a window of 502s.
5. The 5-min i/o-timeout log noise disappears once the route is gone (no need to touch `check-routes.py` for helm).

---

## OPS-1312 — VNC bridges (:6080 / :6082, /apps/vnc)

### Current state on idc02
- `websockify-vms-mn01.service` — `100.123.163.11:6082` -> mn01:5900, active since 2026-10-17 15:35 (OPS-0725 migration, tailnet-IP bind).
- `websockify-macbook.service` — `100.123.163.11:6080` -> kk-macbook:5900, active since 2026-10-17 15:25.
- `ss -tnp`: **no established connections** on 6080/6082 at audit time.
- Journal since 2026-10-24: **10,814 `405 Method Not Allowed` lines from 100.68.142.13 (tony-dell), zero successful WebSocket/handshake/session markers**. The 405 flood is health-probe noise, not usage.

### Consumers found
1. **Route-health probe explains all 405s.** `check-routes.py` iterates proxy routes including `vnc-ws`, `vnc-ws-mn01`, `vnc-ws-macbook` (`ssot.routes.yml:196-198`) and does a plain `GET http://100.123.163.11:6082/` — websockify requires an Upgrade handshake and answers 405. Edge logs show only 3 vnc entries in 3000 lines (static-page checks), no real proxy sessions.
2. **Live edge routes.** `stacks/web/Caddyfile:316-328`: `/apps/vnc/ws` and `/apps/vnc/ws-mn01` -> `100.123.163.11:6082`; `/apps/vnc/ws-macbook` -> `100.123.163.11:6080`; plus static `/apps/vnc/*` file_server. Mirrored in `ssot.routes.yml:196-198` and generated `stacks/web/public/apps/routes.json:434-455`.
3. **noVNC UI auto-connects to the bridge.** `stacks/web/public/apps/vnc/vnc.html:177` — `readQueryVariable('path', 'apps/vnc/ws')` defaults to the mn01 bridge. `index.html` in both `vnc/` and `vms/` redirects to `vnc.html`. So simply opening the VNC tile opens a websocket to :6082.
4. **Home Assistant cast dependency.** `docs/ssot/infrastructure/ssot.home-assistant.automations.yml:253` explicitly lists `websockify-vms-mn01.service: ":6082 -> mn01:5900 (vms cast path)"`; `audit-cast.timer` (lines 247-250) kills orphan x11vnc/websockify and stops cast units when `cast_enabled=off`. The unit is part of the cast-path model, not an orphan.
5. **cast-browser is an active consumer.** `~/.local/bin/cast-browser-server.mjs:41` on both tony-dell and tony-omen defines `vms: 'http://tony-dell/apps/vnc/vnc.html'`, with special vnc.html handling at line 301. A "cast vms" command drives a headless Chrome at that URL, which then opens the ws bridge.
6. **App tile + health check.** `apps.yml:456-462` has the VNC tile -> `/apps/vnc/`. `ssot.health.home.apps.yml:569-580` (`app-vnc`) checks only the static page (`https://…/apps/vnc/`, expect 200), so it would stay green even if the bridges were stopped — a misleading signal.

### Recommendation
Do **not** simply stop/remove the units. No real sessions in 30 days, but the bridge is still wired into a user-facing app and two automation paths. If retirement is still wanted, sequence a coordinated change:
1. Decide the replacement for the `vms` cast path (or accept that "cast vms" stops working) and update `cast-browser-server.mjs:41` on both tony-dell and tony-omen.
2. Remove the VNC app tile (`apps.yml:456-462`) and/or change the noVNC default path; remove static `/apps/vnc` + `/apps/vms` routes if the app itself is going.
3. Remove `/apps/vnc/ws*` proxy routes from Caddyfile (316-328), `ssot.routes.yml` (196-198), `routes.json`, and the listener entries at `ssot.routes.yml:140-141` / `ssot.migrated-units.yml:139-148`.
4. Update `ssot.home-assistant.automations.yml:253` and the cast-failure scenarios; remove the websockify units from `ssot.audit.hosts.yml` expected-unit lists (327-328, 585, 2294-2295) and `ssot.security.tony-dell.yml` historical listener notes.
5. Stop/disable `websockify-macbook.service` and `websockify-vms-mn01.service` on idc02 last.
6. If the only goal is to stop the 405 log flood, the minimal fix is to mark the three `vnc-ws*` routes `expect_down: true` in `ssot.routes.yml` (or teach `check-routes.py` to skip ws routes) — **not** to remove the bridges.

---

## Shared note
Both cards were triaged as "low-risk batch, if both audits come back dead". Only helm came back dead. OPS-1310 can proceed; OPS-1312 needs a decision about the `vms` cast path before any host changes. No changes were made in this audit.

## Post-audit actions (later the same day, 2026-11-23)
- **OPS-1310 — executed and closed.** Route/renderer/registry/static bundle/SSOT refs removed, helm.service stopped and disabled on idc02, edge `/apps/helm` verified 404, no `:3003` listener. Chaba commit `df27d73d23` on master; restore runbook `docs/kb/retired-apps/helm.md`; lesson `lesson-e1e15af7e11d`. Board card `helm-retire-leftovers` moved to done.
- **OPS-1312 — planned and executed later the same day.** Tony chose full coordinated retirement including the cast path; Option A (retire the `vms`/`macbook` cast aliases) was confirmed from cast journals and applied end-to-end. Phase 1 config/SSOT/registry commit `7f4a5dece9` plus docs follow-up `059b077331` on chaba master; cast aliases removed on tony-dell + tony-omen; websockify units stopped/disabled on idc02 and unit files renamed `*.disabled-ops1312`; edge routes verified 404 and no `:6080`/`:6082` listeners. Full plan and execution evidence: `vnc-bridge-retirement-plan-ops1312.md`; restore runbook `docs/kb/retired-apps/vnc-bridges.md`.
