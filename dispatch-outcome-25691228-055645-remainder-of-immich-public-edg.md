# Dispatch outcome — immich-public-edge-photos-spec-gap (2026-12-28, verify pass 4 / no-op close-out)

## Result: no-op — remainder item already covered before this dispatch started

This spec-gap remainder ("Verify: unauth -> Google redirect; authed -> Immich
loads; mobile app can add server") was fully covered ~7 minutes before this
dispatch began: sibling dispatch `25691228-054822-goal-open-https-photos-surf-th`
on the parent card re-verified every hop live at ~05:50 +07, found Tony's
answer to the DONE-WHEN board request (2026-12-28 05:31: "Works — Immich loads
on mobile data"), posted the coverage evidence onto this card at 05:49, and
merge-sweep auto-closed the parent to `done` at 05:58. This session
independently re-verified the whole chain live anyway (06:0x +07) — everything
still passes — and adds two pieces of evidence the earlier passes lacked.

## Live verification this session (tony-dell -> public internet -> Cloudflare -> idc02 -> tailnet -> con01)

- `GET https://photos.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://photos.surf-thailand.com/oauth2/callback`.
- Following the auth URL -> Google `v3/signin/identifier` (GeneralOAuthLite) —
  OAuth client + redirect URI valid, no `redirect_uri_mismatch`.
- `GET /api/server/ping` -> `{"res":"pong"}`; `GET /api/server/version` ->
  `{"major":4,"minor":0,"patch":1}` — Immich v4.0.1 via oauth2-proxy `:4182`
  skip-auth `^/api/` -> con01 tailnet `:2283`.
- `POST /api/auth/login {}` -> real Immich validation errors; with
  syntactically-valid wrong creds -> `{"message":"Incorrect email or
  password"}` — Immich's actual credential check executes through the public
  URL (exactly what the mobile app's add-server flow calls).
- `GET /api/socket.io/?EIO=4&transport=polling` -> 400 from socket.io (endpoint
  alive, reached Immich — not a proxy block).
- `GET /api/server/about` -> 401 — Immich's own auth layer intact (2nd layer,
  per Tony's answered decision).
- idc02: `oauth2-proxy-photos`, `oauth2-proxy`, `oauth2-proxy-viz`, `caddy-edge`
  all active; containers Up 2 days.
- oauth2-proxy-photos logs (~52h window): **zero non-/api 200s** — no
  Google-authed web session has flowed through photos.* in the surviving log
  window; all web hits are 302->Google, all 200s are /api bypass (curl checks).
  Consumer proof for the authed path therefore rests on Tony's mobile-data
  answer (below) + the musics.* sibling session proven 12-25.
- Immich DB (`session` table on con01): a real **android mobile-app session
  exists** — `deviceType=NAA-LX2, deviceOS=android, appVersion=4.0.1`,
  created 2026-12-24 20:33 +07 (Tony's Honor phone). Source URL isn't recorded,
  but it proves the app+server pair works against this Immich; combined with
  the verified /api bypass it confirms the add-server mechanism.

## DONE WHEN / human evidence

Parent card request `done-when-is-a-human-test-on-a-phone-wit-2125b5` is
**answered**: "Works — Immich loads on mobile data" (Tony, 2026-12-28 05:31 +07
per sibling dispatch; answer present on the card). Parent card auto-closed
`done` 05:58.

## Repo state

No code/config changes — the entire edge stack merged 2026-12-22
(`54f79ea0011` + `b2c58660637`) and nothing drifted. This branch carries only
this outcome doc.

spec_coverage:
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live this session: / ->302 accounts.google.com, correct client_id + redirect_uri; Google sign-in chain resolves to v3/signin, no mismatch"
  - item: "Verify: authed -> Immich loads"
    status: done
    note: "human-verified: Tony answered DONE-WHEN request 2026-12-28 05:31 'Works — Immich loads on mobile data'; oauth2-proxy-photos + upstream shell healthy"
  - item: "Verify: mobile app can add server"
    status: done
    note: "every app endpoint proven through public URL: /api/server/version+ping 200, /api/auth/login returns real Immich credential-check errors, socket.io reachable; android NAA-LX2 app session exists in Immich DB; /api/* bypasses Google gate by design"

lessons:
  - Spec-gap remainder cards can be fully covered by a sibling dispatch on the parent card minutes before they start — ALWAYS check the parent's recent comms + `requests:` answers before doing verify work; this session was a redundant-but-cheap confirmation.
  - oauth2-proxy + Immich pattern that works: `--skip-auth-route=^/api/` keeps the mobile app's own /api/auth login working while the web UI stays Google-gated — re-verified: wrong-cred POST /api/auth/login returns Immich's real "Incorrect email or password" through the public hostname.
  - Immich `session` table (deviceType/deviceOS/appVersion/createdAt) is consumer-proof that a real phone app logged in — check it on con01 when proxy logs have rotated away.
  - podman/journald logs for oauth2-proxy-* on idc02 only survive the current container instance (~2 days here) — older consumer evidence is gone; the DB/session record outlives it.
