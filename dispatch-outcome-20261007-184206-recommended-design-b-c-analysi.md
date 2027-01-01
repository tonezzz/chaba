# dispatch outcome — edge-ha restructure B+C (2026-10-07)

Card: `edge-ha-restructure-subdomain-cloudflare-4ff3ad` (decision card —
design B+C already chosen; this session produced all repo-side artifacts
and the operator runbook. No pushes, no deploys, no live edge changes.)

## What changed

- **`docs/ssot/infrastructure/ssot.routes.yml`** — new `cf-tunnel` edge
  (cloudflared, connectors idc02+idc03); new `public:` map — the
  subdomain design captured in SSOT: `ada.` (open, ada-pi-pwa via idc03
  caddy-edge vhost), `ha-tony.` (cf-access, direct to
  tony-dell:8123), `board.` + `monitor.` (cf-access, tony-dell-web
  vhosts). `failover:` on ada-tony/ada-michael → idc01 standby edge.
- **`scripts/render-routes.py`** — emits `failover: [{http, ws}]` and the
  `public` map into routes.json; emits named vhost site blocks
  (`board.`, `monitor.` — service at root path, legacy `/apps/*` prefix
  preserved, API handles re-emitted inside) for `edge: tony-dell-web`
  hosts; validates the new fields.
- **`stacks/web/public/apps/routes.json` + `stacks/web/Caddyfile`** —
  regenerated (Caddyfile re-synced byte-identical to generated output).
- **`stacks/tony-dell/tony-ha/www/ada-{voice,chat}-card.js`** — ws
  resolver returns an ordered endpoint list (instance-aware
  `ada-<instance>` with ada-tony fallback + failover alternates); on a
  socket that closes before open the card walks alternates BEFORE the
  key re-mint path — a dead edge no longer wipes a good device key.
  4401 (real backend rejection) never rotates.
- **`stacks/services/cloudflared-edge/`** — new portable stack:
  `cloudflared-edge.container` (remotely-managed `edge-ha` tunnel,
  `tunnel run --token`, EnvironmentFile), `install.sh`, `stack.yml`,
  `README.md` runbook (ingress table, Access policy per host, migration
  order, rollback).
- **`stacks/idc03/caddy-edge/Caddyfile.subdomains`** — reference snippet:
  refactor `api.*` into an `ada_public` snippet imported by both
  `api.` and `ada.surf-thailand.com`.
- **`docs/ssot/jobs/infrastructure/2026-10-07-edge-ha-restructure-b-plus-c.yml`**
  — decision record + phased migration + followups.

## SSOT drift fixed (probe-verified)

- `camwall-idc02`/`camwall-idc03` tailnet IPs were swapped
  (100.102.134.91 ↔ 100.123.163.11).
- `input-bridge` `host:` said idc02 but answers on idc03's tailnet IP.

## Verification

- `node scripts/ssot-validate-all.mjs` → 1629/1629 valid.
- `python3 scripts/render-routes.py --caddy` → 47 routes, only
  pre-existing shadow warnings; `caddy validate` → Valid.
- `node --check` on both edited cards → OK.
- routes.json `ada-tony.failover[0].ws` =
  `wss://idc01.taila0626a.ts.net/apps/ha/ada-tony/ws`.

## Remaining = operator steps (runbook in the stack README)

1. Create remotely-managed tunnel `edge-ha` (Zero Trust dashboard), put
   `TUNNEL_TOKEN` in `~/.config/secrets/cloudflared-edge.env` on idc02
   + idc03, `bash install.sh` on both.
2. Apply `ada.*` vhost to the live idc03 caddy-edge Caddyfile (verify
   paths against live file first); deploy regenerated dell Caddyfile.
3. CF Access apps per host (`ha-tony`, `board`, `monitor`; `ada` open).
4. Verify per-host through the tunnel, then repoint CF DNS last —
   `api.*`/sslip/Caddy stay as rollback until soak.
5. LINE/TG webhook URLs → `ada.surf-thailand.com` after `ada.*` verified.

Followups noted: start idc01 standby ada-* bundle before relying on
failover; `ssot.security.idc03.yml` is still missing; idc01 joins as a
3rd connector later.
