# oauth2-proxy edge gates (idc02)

Three oauth2-proxy quadlets fronting public surf-thailand.com hostnames
with Google OAuth (allowlist: `~/.config/oauth2-proxy/emails.txt`):

| Unit | Listen | Upstream | Hostname | Notes |
|---|---|---|---|---|
| oauth2-proxy-music | 127.0.0.1:4180 | tony-dell tailnet :4533 | musics.surf-thailand.com | Navidrome; `/rest/*` skip-auth (Subsonic clients use navidrome creds) |
| oauth2-proxy-viz | 127.0.0.1:4181 | tony-dell tailnet :8322 | musics.surf-thailand.com/viz* | kk-viz player; `--proxy-prefix=/viz`; MUST stay gated (page embeds navidrome token) |
| oauth2-proxy-photos | 127.0.0.1:4182 | con01 tailnet :2283 | photos.surf-thailand.com | Immich; `/api/*` skip-auth so the mobile app's own login works |

All bind loopback only (caddy-edge is `Network=host` on the same host).
Shared OIDC client + cookie secret in `~/.config/secrets/oauth2-proxy.env`;
music+viz share `cookie-domain=musics.surf-thailand.com` so one Google
login covers both.

Cards: `kk-music-public-edge`, `immich-public-edge-photos`.
DNS: CNAMEs in `ansible/inventory/cloudflare/dns-records.surf-thailand.yml`,
converged via `cloudflare-dns-converge.yml` (gated).
Caddy routes: site blocks at the end of `ansible/files/idc02/caddy/Caddyfile`,
installed to `~/.config/caddy/Caddyfile` on idc02 + `caddy reload`.

Install: `bash install.sh` on idc02 (see script header for prereqs).
