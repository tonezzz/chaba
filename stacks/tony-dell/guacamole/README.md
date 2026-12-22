# Guacamole pilot — tony-dell

Browser-based remote desktop (RDP/SSH/VNC) via Apache Guacamole 1.6.0.
Pilot scope: tony-dell host, tailnet/LAN edge only, first target tony-macbook.

## Components

- `guacd.container` / `guacamole.container` — podman quadlets, live at
  `~/.config/containers/systemd/` on tony-dell (user units).
- Podman network `guac-net` — internal only; guacd is NOT host-published.
  Recreate: `podman network create guac-net`.
- Web app publishes `127.0.0.1:8090` only; browsers reach it through the
  Caddy edge at `/apps/guac/` (custom block in `stacks/web/Caddyfile` —
  strips `/apps/guac`, rewrites to the app's `/guacamole` context).

## Database

JDBC auth in the existing `chaba-postgres-16` container, database
`guacamole`, role `guacamole`. Schema applied from the upstream
`postgresql/schema/001-create-schema.sql` + `002-create-admin-user.sql`
(inside the `guacamole` container's extensions dir). Admin user `tony`
created via `002-create-admin-user.sql` with a generated password —
hash = SHA256(password + UPPERCASE-HEX salt); credentials live in
`~/.config/secrets/guacamole-admin.env` (GUACAMOLE_ADMIN_USER/PASSWORD),
DB password in `~/.config/secrets/guacamole-postgres.env`.

## Connections (created via REST API, stored in DB)

- `tony-macbook SSH` — ssh, 100.77.76.112:22, user tony, private-key auth
  (`~/.ssh/id_cascade` embedded as a connection parameter — stored in the
  guacamole DB; acceptable for pilot, revisit with a dedicated key).
- `tony-macbook RDP` — rdp, 100.77.76.112:3389, user tony; password
  parameter intentionally empty — set it in the Guacamole UI (connection
  edit) or via API once the macbook login password is available.

## Ops

- Logs: `podman logs guacamole` / `podman logs guacd`
- Restart: `systemctl --user restart guacamole.service guacd.service`
- Route registry: `docs/ssot/infrastructure/ssot.routes.yml`
  (service `guacamole`, route `guac`, `auth: guacamole-native`).

## Not done yet (pilot follow-ups)

- Ansible playbook for quadlet + DB bootstrap (authelia-deploy.yml pattern).
- Public edge / oauth2-proxy or Authelia forward-auth gating — currently
  guacamole-native login only, edge is tailnet/LAN.
- tony-dell as an RDP *target* (xrdp already runs on :3389).
