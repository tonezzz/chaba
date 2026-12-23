# Dispatch outcome — authelia-totp-sso-pilot (2026-12-05)

## Result: DONE — pilot live and verified end-to-end

Authelia 4.39.28 forward-auth SSO pilot is running on tony-dell. Exactly
one route (`/apps/authelia-pilot/*`) requires Authelia password + TOTP
before the static pilot page is served. Full loop verified with curl
evidence (posted to card comms):

- unauth `GET /apps/authelia-pilot/` → **302** → portal
  `https://tony-dell.taila0626a.ts.net:8446/?rd=...&rm=GET`
- wrong TOTP → **403** rejected
- correct TOTP → `authentication_level: 2` → pilot **200**
- `POST /api/logout` → session destroyed → pilot **302** again

## What changed

**Live on tony-dell (deployed, not in this worktree's git):**
- `~/.config/containers/systemd/authelia.container` (quadlet) →
  `authelia.service` active, `127.0.0.1:9091` only
- `~/.config/authelia/` config + sqlite data (live tier per
  host-hygiene-rules)
- `~/.config/secrets/authelia.env` + `authelia-login.env` (0600,
  on-target only — session/storage/JWT secrets, password, TOTP secret)
- `tailscale serve --https=8446` → `127.0.0.1:9091`
- Live Caddyfile (chaba-tony-dell mirror) pilot block + `caddy reload`

**Repo artifacts (this worktree):**
- `stacks/tony-dell/authelia/` — quadlet + configuration.yml +
  users_database.yml.j2 (hash templated, never committed)
- `stacks/web/public/apps/authelia-pilot/index.html` — pilot page
- `stacks/web/Caddyfile` + `scripts/render-routes.py` CUSTOM_BLOCKS —
  gated route block
- `ansible/playbooks/authelia-deploy.yml` — gated
  (`-e authelia_apply=true --limit tony-dell`), generates all secrets
  on-target
- `docs/ssot/infrastructure/ssot.routes.yml` — route + service + :8446
  serve mount (watchdog `check-serve-config.py` stays green)
- `docs/ssot/infrastructure/ssot.security.tony-dell.yml` —
  expected_exposure + tailscale.serve :8446 (tailnet-only)
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — authelia.service
- `docs/kb/authelia-forward-auth.md` — runbook (architecture, verified
  flow, Caddy gotchas, API cheat sheet, rollback, extension recipe)
- `docs/ssot/jobs/security/2026-12-05-authelia-forward-auth-pilot.yml`
  — job record
- `reports/audit-hosts/tony-dell-20261205-142327.yml` — audit output

## Key findings (the hard part)

Caddy `forward_auth` on this edge initially 400'd. Two root causes:

1. `handle_path` strips `{uri}` → `X-Forwarded-Uri` became `/`.
   Fixed by using `handle` (no strip) + `root * /srv/public`.
2. The edge is a double proxy (`tailscale serve :443 → :80 →
   reverse_proxy → :8080`); the `:80` hop force-sets
   `Host: 127.0.0.1:8080` and reports scheme `http`. Authelia rejects
   http targets and missing host. Fixed with `header_up
   X-Forwarded-Proto "https"` + `header_up X-Forwarded-Host
   "tony-dell.taila0626a.ts.net"` **inside** the `forward_auth` block —
   all `reverse_proxy` subdirectives pass through. `request_header`
   does NOT propagate to the auth subrequest.

TOTP enrollment was done via Authelia's API (elevation OTC from the
filesystem notifier → PUT register → POST token). The same secret is
stored on-target in `authelia-login.env` for future verification; Tony
can enroll his own authenticator app via the portal QR at :8446 (the one
remaining human step — backup codes shown once).

## Audit

`scripts/audit-hosts.py --host tony-dell` → report written; `authelia.service`
active/generated, no delta. Deltas reported are pre-existing drift
unrelated to this card (missing dell timers, undeclared services).

## Rollback

Instant per-route: delete the `handle /apps/authelia-pilot*` block from
the live Caddyfile + reload. Full removal steps in the runbook.

## How to verify

```
curl -sk -o /dev/null -w '%{http_code} %{redirect_url}\n' \
  https://tony-dell.taila0626a.ts.net/apps/authelia-pilot/   # -> 302 portal
curl -sk https://tony-dell.taila0626a.ts.net:8446/api/health  # -> OK
systemctl --user status authelia.service                     # on tony-dell
```

lessons:
- Caddy forward_auth on tony-dell's double-proxy edge (:443 serve -> :80 -> :8080) needs header_up X-Forwarded-Proto https + X-Forwarded-Host INSIDE the forward_auth block; request_header does not reach the auth subrequest, and handle_path strips {uri} breaking X-Forwarded-Uri — use handle.
- Authelia rejects http target URLs ("insecure scheme") and missing X-Forwarded-Host with 400 — inner Caddy hops that rewrite Host/scheme must be compensated at the auth subrequest.
- Authelia TOTP can be fully enrolled+verified via API: elevation OTC lands in the filesystem notifier log, PUT /api/secondfactor/totp/register returns base32_secret, POST register {token} commits; POST /api/secondfactor/totp wants flow as a STRING.
- Caddyfile mirror-sync replaces the file inode — podman exec caddy reload can serve stale config; restart web.service when edits don't take.
- secrets-vault pattern that worked: generate argon2id hash via `podman run --rm --entrypoint /app/authelia ... crypto hash generate argon2 --variant argon2id | awk '{print $2}'` to strip the "Digest: " prefix.
