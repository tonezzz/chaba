# Dispatch outcome — immich-public-edge-photos (2026-12-25)

## Result: already deployed + verified — re-verified live today, no changes needed

The full edge stack shipped 2026-12-22 (card comms: "DEPLOYED + VERIFIED ~19:20")
and is merged on master (`54f79ea0011` edge: musics+photos public hostnames via
oauth2-proxy Google gate; `b2c58660637` oauth2-proxy unit-name fix). This
dispatch re-verified every hop live on 2026-12-25 — including after today's
Immich v3.4.2 -> v4.0.1 + Postgres 14->19 upgrade
(`docs/ssot/jobs/infrastructure/2026-12-25-immich-v4-pg19-upgrade.yml`).

## Live verification (mn01 -> public internet -> Cloudflare -> idc02 edge -> tailnet -> con01)

- DNS: `photos.surf-thailand.com` resolves to Cloudflare proxied IPs
  (104.21.74.33, 172.67.196.69). Record declared at
  `ansible/inventory/cloudflare/dns-records.surf-thailand.yml:44`
  (CNAME -> edge.surf-thailand.com, proxied:true).
- Unauthenticated web path: `GET /` and `GET /auth/login` -> 302 to
  accounts.google.com OAuth, client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  redirect_uri `https://photos.surf-thailand.com/oauth2/callback`.
- API bypass (mobile-app path): `GET /api/server/ping` -> 200 `{"res":"pong"}`;
  `GET /api/server/version` -> `{"major":4,"minor":0,"patch":1,...}` — Immich
  v4.0.1 reachable end-to-end through oauth2-proxy `:4182`
  (`--skip-auth-route=^/api/`) -> con01 tailnet `:2283`, post-upgrade.
- Shared deployment confirmed: `musics.surf-thailand.com` also 302s to Google
  OAuth with its own redirect_uri — the ONE oauth2-proxy fleet serves both
  hostnames as specced.
- `GET /oauth2/callback` bare -> oauth2-proxy error page (expected; real flow
  carries code+state).

## Repo state (all on master)

- `ansible/inventory/cloudflare/dns-records.surf-thailand.yml` — photos +
  musics CNAMEs -> edge.surf-thailand.com, proxied:true.
- `ansible/files/idc02/caddy/Caddyfile` — `photos.surf-thailand.com` site block
  -> `reverse_proxy 127.0.0.1:4182`.
- `stacks/idc02/oauth2-proxy/` — 3 quadlets: `oauth2-proxy.container` (:4180
  musics -> navidrome tony-dell:4533), `oauth2-proxy-viz.container` (:4181
  /viz -> kk-viz), `oauth2-proxy-photos.container` (:4182 ->
  http://100.72.146.39:2283, skip-auth `^/api/`, cookie-domain photos.*).
- SSOT: `ssot.routes.yml` edge entries (lines ~138-146, 186-190) and
  `ssot.data-catalog.yml` immich `public_edge` note.

## Remaining — human DONE WHEN

"Tony/KK open the URL on mobile data (no tailnet) and reach Immich" cannot be
agent-verified: completing Google OAuth needs Tony/KK's Google account
(allowlist `~/.config/oauth2-proxy/emails.txt` on idc02), and the mobile-data
test needs their phones. Everything up to the Google redirect is proven live;
the post-auth hop is stock oauth2-proxy -> Immich reverse proxy.

## Notes

- Sibling card `kk-music-public-edge` spec still names
  `photos.surf-thailand.com` as the Navidrome hostname — stale; the deployed
  split is `musics.*` (music) / `photos.*` (Immich). Flagged via board comment
  on that card.
- Immich mobile app path is unblocked: all `/api/*` bypasses the Google gate,
  so the app's own `/api/auth` login works; the web UI stays Google-gated with
  Immich login as second layer (Tony's answered decision).

spec_coverage:
  - item: "Google OAuth client + redirect URIs for both hostnames"
    status: done
    note: "shared web client 517766007004-...cnrv96the19gfjn00dm9t3v7e32scdom; live 302s on both hostnames carry correct redirect_uri"
  - item: "oauth2-proxy on idc02, Google provider, email allowlist (tony + kk)"
    status: done
    note: "stacks/idc02/oauth2-proxy/ quadlets merged + live 302s prove instances running; emails.txt allowlist lives on idc02 (not host-readable from this session)"
  - item: "DNS: photos.surf-thailand.com CNAME -> edge.surf-thailand.com proxied:true + gated converge"
    status: done
    note: "dig resolves via Cloudflare; record declared dns-records.surf-thailand.yml:44"
  - item: "Caddy edge route: photos -> oauth2-proxy -> con01 tailnet :2283"
    status: done
    note: "Caddyfile site block on master; live /api pong+version prove the full chain"
  - item: "Verify: unauth -> Google redirect; authed -> Immich loads; mobile app can add server"
    status: partial
    note: "unauth->Google redirect verified; /api bypass returns Immich v4.0.1 post-upgrade; post-Google-auth load + on-phone add remain Tony/KK's DONE WHEN"

lessons:
  - Re-dispatched card whose comms already say DEPLOYED+VERIFIED: verify live first (public DNS + unauth 302 + /api bypass) before assuming work remains — whole edge chain is provable without host access.
  - oauth2-proxy + Immich pattern that works: `--skip-auth-route=^/api/` keeps the mobile app's own /api/auth login working while the web UI stays Google-gated.
  - Bare `GET /oauth2/callback` returns oauth2-proxy's 500 error page — expected without code+state, not a fault signal.
