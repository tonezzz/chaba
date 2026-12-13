# OPS-1312 — VNC bridge retirement plan (coordinated, no changes made)

Prepared 2026-11-23 from the read-only consumer audit (`idc02-consumer-audit-ops1310-ops1312.md`).
**Nothing has been stopped, removed or mutated.** This is the plan Tony asked for when choosing "Plan full coordinated retirement incl. cast path".

## Why this cannot be a simple `systemctl stop`

| Signal | Finding |
|---|---|
| Real VNC sessions | 0 established in 30 days of journal; 10,814 `405 Method Not Allowed` lines are `check-routes.py` GETting a WebSocket-only endpoint |
| Edge routes | `/apps/vnc/ws`, `/apps/vnc/ws-mn01` → `100.123.163.11:6082`; `/apps/vnc/ws-macbook` → `:6080` — all live |
| User-facing app | `/apps/vnc/` tile exists; `vnc.html:177` auto-opens `apps/vnc/ws` (mn01 bridge) |
| Cast automation | `ssot.home-assistant.automations.yml:253` names `websockify-vms-mn01.service` as the `vms` cast path; `audit-cast.timer` manages it |
| cast-browser | `cast-browser-server.mjs:41` on **tony-dell and tony-omen** maps `vms` → `http://tony-dell/apps/vnc/vnc.html` (with `MACBOOK_VNC_PASSWORD`), with special vnc.html handling at line 301; legacy alias `macbook` → `vms` |
| Health check gap | `app-vnc` (`ssot.health.home.apps.yml:569-580`) checks only the static page — it stays green with both bridges dead |

The 405 flood is probe noise, not usage; but the bridges are still wired into two automation paths and a user-facing app tile.

## Gate 0 — decision required before any host change

Decide the fate of the `vms` (and inherited `macbook`) cast aliases in `cast-browser-server.mjs` on **both** tony-dell and tony-omen:

- **Option A (recommended): retire the cast path.** Remove the `vms` key and the `macbook` alias, remove the vnc.html special-case at line 301, and let HA sentence_map / cast commands that request `vms` fail visibly rather than open a dead bridge. Prerequisite: confirm nobody still issues "cast vms"/"cast macbook" via HA voice or the cast UI. Evidence: zero sessions in 30 days.
- **Option B: replace the target.** Keep the alias but point it at a supported cast surface (e.g. `/apps/vcast/` or another live display path), and drop the vnc.html-specific handshake/password logic. Requires a named replacement and a live end-to-end cast test before the bridges stop.
- **Option C: keep bridges, silence only the probe noise.** Mark the three `vnc-ws*` routes `expect_down: true` in `ssot.routes.yml` (or teach `check-routes.py` to skip WebSocket routes). No retirement — smallest change, stops the 405s.

Nothing below executes until one of A/B is chosen. C is a separate, much smaller card.

## Phase 1 — config and registry (reversible, no host impact)

Work from a writer worktree, not the `role=exec` checkout `/home/tony/CascadeProjects/chaba`.

1. `stacks/web/Caddyfile:316-328` — remove the `handle` blocks for `/apps/vnc/ws`, `/apps/vnc/ws-mn01`, `/apps/vnc/ws-macbook`. Keep or remove the static `/apps/vnc/*` file_server depending on Gate 0 (A removes it, B keeps it).
2. `scripts/render-routes.py` — remove the corresponding `CUSTOM_BLOCKS` entries; re-render with `python3 scripts/render-routes.py --caddy && python3 scripts/render-routes.py --check`.
3. `docs/ssot/infrastructure/ssot.routes.yml` — remove the `vnc-ws*` proxy routes (196-198) and the listener entries (140-141). Mirror in `ssot.migrated-units.yml:139-148`.
4. Remove the generated `routes.json` vnc-ws entries by re-rendering (do not hand-edit).
5. If Option A: remove the VNC app tile from `stacks/web/public/apps/apps.yml:456-462`, the static `/apps/vnc` and `/apps/vms` routes, and `stacks/web/public/apps/vnc/` + `vms/` assets. Update the `app-vnc` health entry in `ssot.health.home.apps.yml` (remove it, or repoint if a replacement app exists).
6. Update `ssot.home-assistant.automations.yml:253` and the cast-failure scenarios; remove the websockify units from `ssot.audit.hosts.yml` expected-unit lists (327-328, 585, 2294-2295) and the historical listener notes in `ssot.security.tony-dell.yml`.
7. Commit, push, land on master. Deploy the Caddyfile to the served checkout (`chaba-tony-dell`) and restart the bind-mounted container with `systemctl --user restart web` — a bare `caddy reload` serves the stale inode (see `docs/kb/host-reboot-verification.md:178-183`).
8. Add a `docs/kb/retired-apps/vnc-bridges.md` restore runbook: unit definitions (`websockify-vms-mn01`: `:6082 → mn01:5900`; `websockify-macbook`: `:6080 → kk-macbook:5900`), Caddy blocks, SSOT entries, and cast alias lines.

## Phase 2 — cast clients (do not skip)

1. Edit `~/.local/bin/cast-browser-server.mjs` on **tony-dell and tony-omen** per Gate 0 (remove or repoint the `vms` key, `macbook` alias, and `if (url.includes('vnc.html'))` branch around line 301).
2. Restart the cast-browser service on both hosts; verify `cast-browser` still serves its other keys (smart-home, dossier, panel, yolo) and that a `vms` request now fails fast or reaches the chosen replacement.
3. Check `ssot.home-assistant.automations.yml` sentence_map for `vms`/`macbook` phrases and update or remove them.
4. Verify `audit-cast.timer` no longer expects to kill/restart the websockify units.

## Phase 3 — host changes last

1. On idc02, stop each unit and disable the generated quadlet the same way helm was handled: `systemctl --user stop websockify-macbook.service websockify-vms-mn01.service`, rename `~/.config/containers/systemd/websockify-{macbook,vms-mn01}.container` to `*.disabled-ops1312`, `systemctl --user daemon-reload`, `systemctl --user reset-failed ...`.
2. Confirm `:6080` and `:6082` no longer listen and the units are `not-found`.

## Verification checklist

- `curl -s -o /dev/null -w '%{http_code}' http://localhost/apps/vnc/ws` → 404; `/apps/vnc/` → 404 if Option A, 200 if Option B.
- `ss -ltnp | grep -E ':6080|:6082'` → empty on idc02.
- `systemctl --user status websockify-*` → not-found on idc02.
- `check-routes.py` report has no `vnc-ws*` entries; the 10,814-line 405 flood stops.
- Cast smoke: `vms` behaves per Gate 0; the other cast keys still work.
- `audit-cast` run completes without referencing the retired units.
- Board card OPS-1312 updated with evidence and moved to done only after all above pass.

## Rollback

Restore the renamed quadlet files, `daemon-reload`, `enable --now` both units, revert the Caddyfile/registry/cast-client commits (all in one commit if possible), restart the `web` container, re-run `check-routes.py`. The restore runbook in Phase 1 step 8 keeps the exact unit definitions.

## Open items for Tony

1. Pick Gate 0 option (A/B/C). If B, name the replacement cast target.
2. Confirm no one uses "cast vms"/"cast macbook" any more (voice history / HA usage).
3. Decide whether the whole `/apps/vnc` + `/apps/vms` static app goes, or only the bridges (affects Phase 1 step 5).

## Execution outcome — 2026-11-23 (all phases completed)

Gate 0 resolved to **Option A**: no `cast vms` / `cast macbook` activity in 30 days of cast-browser journals on tony-dell or tony-omen, and the old `/apps/vms` Tailscale Serve mappings were already gone. tony-dell's cast-browser unit was already `retired-to-omen`, so only tony-omen needed a restart.

- **Config (master `7f4a5dece9`, doc follow-up `059b077331`):** removed the `/apps/vnc/ws*` handles and static app from the Caddyfile, the four routes and two listeners from `ssot.routes.yml`, re-rendered `routes.json`, dropped the `vnc` tile/health check/static bundles and dead `/apps/vms/` lab link, updated HA/audit/migrated-units/security SSOT, and wrote `docs/kb/retired-apps/vnc-bridges.md`. `/apps/vms-snap` (XMEye snapshot shim) was deliberately kept.
- **Cast clients:** removed the `vms` key, `macbook` alias, `MACBOOK_VNC_PASSWORD`, `waitForVnc()` and the vnc.html branch from `cast-browser-server.mjs` on tony-dell and tony-omen (backup `*.bak-ops1312` on both). Syntax check passed; tony-omen service restarted and active.
- **Host (idc02):** stopped and disabled both units, renamed the plain systemd user files to `websockify-*.service.disabled-ops1312` (no quadlets existed), daemon-reloaded and reset failed state.
- **Edge deploy:** applied a targeted Caddyfile edit in tony-dell's served checkout so its local-only `or-panel/api` route was preserved; removed static bundles from the served checkout and the Caddy public roots on tony-dell and mn01 (tarballs in `/tmp/*ops1312*`); restarted the `web` container. Synced tony-dell's route-health registry from master and re-ran the probe.

Verification: `/apps/vnc/ws`, `/apps/vnc/ws-mn01`, `/apps/vnc/ws-macbook`, `/apps/vnc/` and `/apps/vms/` all 404 via the tailnet edge while `/apps/` remains 200; no `:6080`/`:6082` listeners; both units `could not be found`; route-health report has no vnc entries; last websockify journal entries are the 15:37 probe and the 15:40 stop — the 405 flood has ended. Cast smoke: `vms` and `macbook` return `unknown key` immediately; other keys unchanged.

Restore: `docs/kb/retired-apps/vnc-bridges.md` in the chaba repo; the renamed unit files and `/tmp/*ops1312*` backups remain on the respective hosts.
