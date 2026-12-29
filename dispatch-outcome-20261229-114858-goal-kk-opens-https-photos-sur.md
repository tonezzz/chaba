# Dispatch outcome — kk-music-public-edge (2026-12-29 ~11:55 +07, verify pass 6)

## Result: verify-only — edge stack healthy, zero drift; remainder is still KK's first Google login

Same goal re-dispatched ("KK opens https://photos.surf-thailand.com"). Standing
correction on this card (comms 2026-12-22 10:03): the music hostname is
**musics.surf-thailand.com** — photos.* was reassigned to the Immich sibling
edge and correctly 302s to the same Google OAuth client. This dispatch
changed nothing; all machine-checkable spec items re-verified live
(2026-12-29 ~11:50 +07).

## Live verification this session

- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google
  (`/viz/oauth2/callback` via oauth2-proxy-viz) — viz gate intact.
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  sibling edge, same client — healthy).
- `GET /rest/ping.view?u=x&p=x...` on musics -> **200** navidrome 0.65.0 JSON
  `Wrong username or password` — `/rest/*` skip-auth route alive; Tempo/
  Subsonic clients need no Google, only navidrome creds.
- idc02 oauth2-proxy logs (96h): **no `kkgt*` identity has ever completed
  a login**. Last real authed session remains `tonezzzz@gmail.com`
  2026-12-28 13:36-17:35 (+07, real playback incl. getTranscodeStream).
- New noise since pass 5: two more `GET /oauth2/callback` **500**
  "invalid length" (09:57:19 + 09:59:21, UA `Mozilla/5.0 (compatible)`) —
  same scanner pattern as pass 5, not a browser login attempt. `viz`
  proxy still has **zero real-user entries ever**.
- No `answers.jsonl` lines this run — no outstanding requests awaiting
  input on this card.

## spec_coverage

```yaml
spec_coverage:
  - item: "Google OAuth client created (Web application, redirect to oauth2 callback)"
    status: done
    note: "client 517766007004-cnrv96... live; / -> 302 to accounts.google.com with correct redirect_uri on musics.* and photos.*"
  - item: "oauth2-proxy deployed on idc02 edge, Google provider, email allowlist"
    status: done
    note: "oauth2-proxy-{music,viz,photos} running; Tony authed sessions prove allowlist works for tony; kk test-user add is Tony's console action (answered 12-28)"
  - item: "DNS: hostname CNAME -> edge.surf-thailand.com proxied"
    status: done
    note: "musics.* + photos.* resolve through Cloudflare to the edge (cf-ray headers present); converged 2026-12-22"
  - item: "Caddy/edge route -> oauth2-proxy -> tony-dell:4533 Navidrome; viz -> :8322"
    status: done
    note: "music :4180->:4533 skip-auth ^/rest/, viz :4181 proxy-prefix=/viz ->:8322; backends re-verified over tailnet in prior passes, unchanged"
  - item: "Navidrome root-of-host + subsonic auth as second layer"
    status: done
    note: "/rest/* publicly reachable, navidrome answers real auth errors; web UI behind Google gate"
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live 2026-12-29 ~11:50 +07 on /, /viz/, photos.*"
  - item: "Verify: authed -> Navidrome loads"
    status: done
    note: "consumer-proven 2026-12-28: tonezzzz@gmail.com sessions incl. real audio stream; nothing newer since"
  - item: "Verify: Tempo adds https://<host> as server"
    status: partial
    note: "mechanism verified (public /rest/* Subsonic API, navidrome creds = second layer). Actual KK phone-side add unobservable; no kkgt* login in any log yet"
  - item: "Verify: viz player reachable"
    status: partial
    note: "gate verified (/viz/ ->302 Google, upstream serves KK Viz 200 in prior pass). Post-auth page load never consumer-proven — zero real-user viz log entries"
  - item: "DONE WHEN: KK opens URL on mobile data -> login -> music"
    status: not-done
    note: "purely human step: KK must complete Google sign-in (needs her gmails as consent-screen test users). All infra on our side verified ready; tracked on this card + spec-gap card"
```

## Board state

- Posted progress + this outcome summary as card comms.
- No new request raised — spec-gap card already carries
  `verify-remainder-is-machine-verified-una-091db6` asking Tony whether to
  close-with-tracking vs keep-open; re-raising would duplicate.
- Card stays in review pending KK's first login.

## How to verify

```
curl -sI https://musics.surf-thailand.com/                 # 302 -> accounts.google.com
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=x&p=x&v=1.0&c=t&f=json'  # navidrome 0.65.0 auth error
ssh idc02 'podman logs --since 24h oauth2-proxy-music | grep kkgt'   # KK's first login appears here
```

## Lessons

- Scanner noise on `/oauth2/callback` now recurring (500 "invalid length",
  UA `Mozilla/5.0 (compatible)`) — filter it out when grepping for real
  logins; it appears in bursts of 2 roughly every few hours.
- `podman logs --since 24h` on oauth2-proxy-music did not surface
  Tony's 12-28 17:xx session entries even though they are <24h old —
  use `--since 96h` when auditing login history.
