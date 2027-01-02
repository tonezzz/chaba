# Dispatch outcome — immich-public-edge-photos (2026-12-26, verify pass 2)

## Result: already deployed + verified — deeper re-verification, no changes needed

The full edge stack shipped 2026-12-22 (merged `54f79ea0011` + `b2c58660637`)
and was re-verified by dispatch 20261225-214939. This dispatch re-verified
every hop again live on 2026-12-26 ~08:20 +07 and closed the remaining
automatable gaps: the Immich web-UI shell at the upstream, the
`/api/auth/login` path the mobile app uses, the oauth2-proxy health
endpoint, the email allowlist contents, and the installed (not just repo)
Caddyfile/quadlet on idc02. Zero repo commits — nothing to change.

## Live verification (mn01 -> public internet -> Cloudflare -> idc02 edge -> tailnet -> con01)

- `GET https://photos.surf-thailand.com/` -> **302** to accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`, redirect_uri
  `https://photos.surf-thailand.com/oauth2/callback`.
- Following the auth URL -> **200 Google sign-in page** (GeneralOAuthLite),
  no `redirect_uri_mismatch` — OAuth client + redirect URI valid.
- `GET /api/server/version` -> **200** `{"major":4,"minor":0,"patch":1}` —
  Immich v4.0.1 reachable through oauth2-proxy `:4182`
  (`--skip-auth-route=^/api/`) -> con01 tailnet `:2283`.
- `GET /api/server/about` -> 401 `Authentication required` — Immich's own
  auth layer intact (second layer, per Tony's answered decision).
- `POST /api/auth/login {}` -> real Immich validation error
  (`email`/`password` required) — the mobile app's own login endpoint is
  reachable through the public URL; the app can add this server.
- `GET /photos` (non-/api path) -> 302 -> Google — web UI stays gated.
- `GET /oauth2/ping` on the public host -> 302 (auth-gated);
  `http://127.0.0.1:4182/ping` on idc02 -> **200 OK** — proxy healthy.
- Upstream direct from idc02: `http://100.72.146.39:2283/` -> **200**
  `text/html` 9743 bytes — Immich's SvelteKit shell (`<html class="dark">`),
  i.e. the exact document the browser gets after Google auth.
- idc02 units: `oauth2-proxy-photos`, `oauth2-proxy`, `oauth2-proxy-viz`,
  `caddy-edge` all **active**; installed Caddyfile has the
  `photos.surf-thailand.com` site block (line 707); quadlet args match repo.
- Allowlist `~/.config/oauth2-proxy/emails.txt` on idc02 contains
  `tonezzzz@gmail.com`, `kkgtaday24@gmail.com`, `kkgt6019@gmail.com`.
- DNS record declared `ansible/inventory/cloudflare/dns-records.surf-thailand.yml:44`
  (CNAME -> edge.surf-thailand.com, proxied:true); live responses carry
  `server: cloudflare` + `cf-ray` — CF proxy in path.

## Repo state (all already on master — nothing to commit)

- `ansible/inventory/cloudflare/dns-records.surf-thailand.yml` — photos +
  musics CNAMEs.
- `ansible/files/idc02/caddy/Caddyfile` — photos site block -> `:4182`.
- `stacks/idc02/oauth2-proxy/` — 3 quadlets incl. `oauth2-proxy-photos.container`
  (con01 tailnet `:2283`, skip-auth `^/api/`, cookie-domain photos.*).

## Remaining — human DONE WHEN

"Tony/KK open the URL on mobile data (no tailnet) and reach Immich" cannot be
agent-verified: completing Google OAuth needs their Google accounts, and the
mobile-data test needs their phones. Every hop up to and including the
post-auth upstream document is now proven; the residual is stock
oauth2-proxy cookie validation + one human login. Raised board request
`done-when-is-a-human-test-on-a-phone-wit-2125b5` with clickable outcomes.
The remainder is already carded as `immich-public-edge-photos-spec-gap`
(queued) — do not re-card.

spec_coverage:
  - item: "Google OAuth client + redirect URIs for both hostnames"
    status: done
    note: "shared client 517766007004-...scdom; live 302 on photos.* carries correct redirect_uri; Google sign-in page 200, no mismatch"
  - item: "oauth2-proxy on idc02, Google provider, email allowlist (tony + kk)"
    status: done
    note: "oauth2-proxy-photos active 12h+ on idc02 :4182; emails.txt verified to contain tonyzzzz + kkgtaday24 + kkgt6019; /ping 200"
  - item: "DNS: photos.surf-thailand.com CNAME -> edge.surf-thailand.com proxied:true + gated converge"
    status: done
    note: "dns-records.surf-thailand.yml:44; live HTTPS via Cloudflare (cf-ray header)"
  - item: "Caddy edge route -> oauth2-proxy -> con01 tailnet :2283, sane proxy headers"
    status: done
    note: "site block live on idc02 (Caddyfile:707); full chain proven by /api 200s + upstream 200 at :2283"
  - item: "Verify: unauth -> Google redirect; authed -> Immich loads; mobile app can add server"
    status: partial
    note: "unauth->Google verified; Immich UI shell (200 text/html) + /api/auth/login validation errors verified through public URL; real Google session + on-phone add remain the human DONE WHEN — board request raised, remainder already carded immich-public-edge-photos-spec-gap"

lessons:
  - Re-dispatched verify-only card: check `git log --grep` + live curl before assuming work remains — this edge shipped 2026-12-22 and two prior dispatches already proved it.
  - oauth2-proxy + Immich pattern that works: `--skip-auth-route=^/api/` keeps the mobile app's own /api/auth login working while the web UI stays Google-gated — verified again: POST /api/auth/login returns real Immich validation errors through the public hostname.
  - Post-auth upstream proof without credentials: curl the tailnet upstream root directly from the edge host (`http://<tailnet>:2283/`) — a 200 text/html shell proves what the browser receives after oauth2-proxy lets the request through.
  - A spec item needing a human login/phone can never close via dispatch — declare it partial honestly and raise a clickable board request; merge-sweep auto-cards the remainder (immich-public-edge-photos-spec-gap already exists — don't re-card).
