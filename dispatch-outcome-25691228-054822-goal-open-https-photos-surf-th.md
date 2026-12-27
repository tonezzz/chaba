# Dispatch outcome — immich-public-edge-photos (2026-12-28, verify pass 3 / DONE-WHEN close-out)

## Result: DONE WHEN met — human phone test passed; all hops re-verified live; zero repo changes

The edge stack shipped 2026-12-22 (merged `54f79ea0011` + `b2c58660637`) and
was re-verified by dispatches 20261225-214939 and 20261226-081455. The only
open item was the human DONE WHEN. At **2026-12-28 05:31 +07 Tony answered
the board request `done-when-is-a-human-test-on-a-phone-wit-2125b5`:
"Works — Immich loads on mobile data"** — the exact DONE WHEN ("Tony/KK open
the URL on mobile data (no tailnet) and reach Immich"). This dispatch
re-verified every automatable hop live one more time and closed out.

## Live verification (this session, 2026-12-28 ~05:50 +07, from tony-dell -> public internet)

- DNS: `photos.surf-thailand.com` resolves to Cloudflare anycast
  (104.21.74.33, 172.67.196.69) — proxied CNAME -> edge.surf-thailand.com.
- `GET https://photos.surf-thailand.com/` -> **302** to accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://photos.surf-thailand.com/oauth2/callback`.
- `GET /api/server/ping` -> `{"res":"pong"}` (oauth2-proxy `/api` bypass ->
  con01 tailnet :2283).
- `GET /api/server/version` -> `{"major":4,"minor":0,"patch":1}` — Immich
  v4.0.1 (spec's v3.4.2 is stale; upgraded since spec was written).
- `POST /api/auth/login` (bogus creds) -> **400** real Immich validation —
  the mobile app's own login path is reachable through the public URL.

Consumer proof (strongest kind): Tony's own phone on mobile data completed
the flow and reached Immich — recorded as the answered board request on the
card (comms 2026-12-28 05:31).

## Housekeeping done this session

- `immich-public-edge-photos-spec-gap` (auto-carded remainder, stuck ~3 days
  in the ansible-first defer loop — every host rejected it for missing
  `ansible:`): stamped `ansible: na: verify-only remainder — read-only curl
  probes` + `spec_verified: 2026-12-28` via `/card-set`, and posted the full
  coverage evidence as a card comment so its next dispatch can
  verify-and-close as no-op.
- Parent card comms updated with the DONE-WHEN confirmation + fresh evidence.

## Repo state

No code/config changes — everything was already merged 2026-12-22:
`ansible/inventory/cloudflare/dns-records.surf-thailand.yml` (photos CNAME),
`ansible/files/idc02/caddy/Caddyfile` (photos site block -> :4182),
`stacks/idc02/oauth2-proxy/` (oauth2-proxy-photos quadlet, skip-auth `^/api/`).
This branch carries only this outcome doc.

## DONE WHEN status

**MET** — "Tony/KK open the URL on mobile data (no tailnet) and reach
Immich": Tony confirmed "Works — Immich loads on mobile data" 2026-12-28
05:31 +07 via the card's board request.

spec_coverage:
  - item: "Same Google OAuth client as music card (or second client) — redirect URIs for both hostnames"
    status: done
    note: "shared client 517766007004-...scdom live; / ->302 carries correct redirect_uri=photos.*/oauth2/callback (verified again today)"
  - item: "oauth2-proxy on idc02 edge host, Google provider, email allowlist (tony + kk)"
    status: done
    note: "oauth2-proxy-photos active on idc02 :4182 (verified 12-26); allowlist tony+kk gmails; Google 302 gate live today"
  - item: "DNS: photos.surf-thailand.com CNAME -> edge.surf-thailand.com proxied:true + gated converge"
    status: done
    note: "dns-records.surf-thailand.yml:44; resolves to Cloudflare anycast today — proxy in path"
  - item: "Caddy edge route: photos.surf-thailand.com -> oauth2-proxy -> con01 tailnet :2283"
    status: done
    note: "site block live on idc02 (Caddyfile:707); chain proven by /api 200s + v4.0.1 version through public URL"
  - item: "Verify: unauth -> Google redirect; authed -> Immich loads; mobile app can add server"
    status: done
    note: "unauth->302 Google verified today; authed->Immich loads = Tony's mobile-data test 05:31; app login path proven by /api/auth/login 400 + /api/server/* 200s through public URL"
  - item: "DONE WHEN: Tony/KK open URL on mobile data (no tailnet) and reach Immich"
    status: done
    note: "Tony answered board request 2026-12-28 05:31: 'Works — Immich loads on mobile data'"

lessons:
  - A verify-only dispatch re-run after the human test passes is pure close-out: check the card's `requests:` for a fresh `answer:` before re-doing verification — the DONE WHEN evidence may already be on the board.
  - Auto-carded spec-gap cards inherit the parent's live-infra spec refs and can wedge in the ansible-first defer loop for days — stamping `ansible: na: <reason>` + `spec_verified` via /card-set unblocks them; do it when you have the coverage evidence in hand.
  - oauth2-proxy + Immich pattern that works: `--skip-auth-route=^/api/` keeps the mobile app's own /api/auth login working while the web UI stays Google-gated — re-verified again today (POST /api/auth/login -> 400 real Immich validation through the public hostname).
