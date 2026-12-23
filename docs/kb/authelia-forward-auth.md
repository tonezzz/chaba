# Authelia forward-auth SSO — pilot runbook (tony-dell)

Card: `authelia-totp-sso-pilot` (2026-12-05). Status: **pilot live** —
one gated route, one user, no fleet rollout.

## What is deployed

- **Authelia 4.39.28** (pinned, released 2026-09-17) as podman quadlet
  `stacks/tony-dell/authelia/authelia.container` → user unit
  `authelia.service`, listening `127.0.0.1:9091` only.
- Config: `stacks/tony-dell/authelia/configuration.yml`
  (file auth backend, argon2id; session cookie domain
  `tony-dell.taila0626a.ts.net`; access_control `two_factor` on
  `^/apps/authelia-pilot`; sqlite storage; filesystem notifier).
- Secrets: `~/.config/secrets/authelia.env` on tony-dell (EnvironmentFile
  in the quadlet — session secret, storage key, reset-password JWT secret).
  Login creds + TOTP secret: `~/.config/secrets/authelia-login.env`
  (0600, on-target only — never in repo).
- Portal exposure: `tailscale serve --https=8446` →
  `https://tony-dell.taila0626a.ts.net:8446/` (tailnet-only).
- Gated route: `handle /apps/authelia-pilot/*` in
  `stacks/web/Caddyfile` (live mirror
  `~/CascadeProjects/chaba-tony-dell/stacks/web/Caddyfile`) with
  `forward_auth 127.0.0.1:9091` → static page
  `stacks/web/public/apps/authelia-pilot/index.html`.

## Verified flow (2026-12-05, curl evidence in card comms)

1. Unauthenticated `GET /apps/authelia-pilot/` → **302** to
   `https://tony-dell.taila0626a.ts.net:8446/?rd=...&rm=GET`.
2. Portal login (password) → TOTP second factor →
   `authentication_level: 2` (`GET /api/state`).
3. Authenticated `GET /apps/authelia-pilot/` → **200** page.
4. Wrong TOTP → 403 rejected; `POST /api/logout` → session destroyed →
   pilot route 302s again.

## Caddy forward_auth gotchas (tony-dell edge specifically)

These cost real debugging time — do not regress them:

- Use **`handle`**, not `handle_path`, for the gated block.
  `handle_path` strips the matched prefix so `{uri}` becomes `/` and
  Authelia builds the wrong target URL.
- The edge is **two Caddy hops**: `tailscale serve :443 → :80 → reverse_proxy
  → 127.0.0.1:8080` (inner site). The `:80` site force-sets
  `Host: 127.0.0.1:8080` upstream and reports scheme `http`, so the inner
  site cannot see the real host/scheme. Fix inside the `forward_auth`
  block (all `reverse_proxy` subdirectives pass through):

  ```caddy
  forward_auth 127.0.0.1:9091 {
      uri /api/authz/forward-auth
      copy_headers Remote-User Remote-Groups Remote-Email Remote-Name
      header_up X-Forwarded-Proto "https"
      header_up X-Forwarded-Host "tony-dell.taila0626a.ts.net"
  }
  ```

  `request_header` does **not** propagate into the auth subrequest —
  `header_up` inside `forward_auth` is the working mechanism.
- Authelia rejects `http` target URLs outright ("insecure scheme") and
  requires `X-Forwarded-Host` — missing either = 400, not a redirect.
- Caddyfile deploys via the hourly mirror sync
  (`chaba-served-mirror-sync.timer`); `podman exec web caddy reload` can
  serve a stale inode after the mirror replaces the file — when in doubt
  `systemctl --user restart web.service`.

## Users / factors

- File backend `users_database.yml` is **generated on-target** from
  `users_database.yml.j2` by `ansible/playbooks/authelia-deploy.yml`
  (never committed with hashes). Password = argon2id hash.
- User `tony`: password + TOTP (SHA1/6/30). TOTP secret lives only in
  `~/.config/secrets/authelia-login.env` on tony-dell.
- Adding a user: edit the on-target users file or re-run the playbook;
  Authelia watches `users_database.yml` and hot-reloads.
- TOTP enrollment for a NEW device (Tony's phone): log into the portal →
  settings → register TOTP → scan QR with Aegis/Google Authenticator/
  Bitwarden. Backup codes are shown once — store them in the password
  manager.

## API cheat sheet (used for verification)

All against `https://tony-dell.taila0626a.ts.net:8446` with a cookie jar:

```
POST /api/firstfactor            {username,password,keepMeLoggedIn:false}
POST /api/secondfactor/totp      {token:"<6-digit>","flow":"1",targetURL}
GET  /api/state                  -> authentication_level 2 = fully authed
POST /api/logout                 {targetURL}
```

Gotchas: `flow` must be a **string**; POST `/api/secondfactor/totp/register`
needs an **elevated** session — `POST /api/user/session/elevation` sends an
OTC to the filesystem notifier (`~/.config/authelia/notifications.log`),
then `PUT /api/user/session/elevation {otc}` elevates.

## Rollback

Instant, per-route: delete the `handle /apps/authelia-pilot*` block from
the live Caddyfile and `podman exec web caddy reload` (or restart
`web.service`). To remove Authelia entirely:

```
systemctl --user disable --now authelia.service
tailscale serve --https=8446 off
rm ~/.config/containers/systemd/authelia.container
# data tier: ~/.config/authelia (live) — keep or remove deliberately
```

## Extending to another route (when pilot graduates)

1. Add a `handle <path>` block mirroring the pilot block (keep `handle`,
   keep the two `header_up` lines — they are edge-specific, not
   route-specific).
2. Add/extend the `access_control.rules[]` `resources` regex in
   `configuration.yml` (or per-route `policy:`).
3. Declare the route in `ssot.routes.yml` + mirror-sync; declare any new
   serve mount in `ssot.security.tony-dell.yml` expected_exposure +
   `tailscale.serve`.
4. `scripts/audit-hosts.py --host tony-dell` after service changes.

Do **not** put forward-auth in front of Home Assistant (breaks websocket /
auth refresh) — see lesson `lesson-6e946950d8a9`.
