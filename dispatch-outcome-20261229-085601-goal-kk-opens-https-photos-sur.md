# Dispatch outcome — kk-music-public-edge (2026-12-29 ~09:00 +07, verify pass 5)

## Result: verify-only — edge stack healthy, zero drift; remainder is still KK's first Google login

Picked up the same goal again ("KK opens https://photos.surf-thailand.com").
NOTE the standing correction on this card (comms 2026-12-22 10:03): the music
hostname is **musics.surf-thailand.com** — photos.surf-thailand.com was
reassigned to the Immich sibling edge and now correctly 302s to the same
Google OAuth client for Immich. This dispatch changed nothing; all
machine-checkable spec items re-verified live.

## Live verification this session (~08:57-09:00 +07)

- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google
  (`/viz/oauth2/callback` via oauth2-proxy-viz) — viz gate intact.
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  edge, same client — sibling card healthy too).
- `GET /rest/ping.view?...` on musics -> **200** navidrome 0.65.0 JSON
  `Wrong username or password` — `/rest/*` skip-auth route alive; Tempo/
  Subsonic clients need no Google, only navidrome creds.
- Tailnet backends from tony-omen: navidrome :4533 (302->/app), kk-viz
  :8322 (**200, serves "KK Viz" HTML**), rclone-serve :8321 (200).
- idc02: `oauth2-proxy-{music,viz,photos}` all **Up 3 days**.

## Consumer-proof check (oauth2-proxy logs, 96h window)

- Last real authed session: `tonezzzz@gmail.com` 2026-12-28 13:36-17:35
  (real playback incl. `getTranscodeStream` 206 ~1MB + navidrome journal
  "Streaming file Neon Hymn"). Nothing newer.
- **No `kkgt*` identity has ever completed a login** — KK still has not
  retried since her 12-26 failure (Google never redirected back; consent
  screen was in Testing). Tony answered 12-28 21:02: add
  kkgtaday24@gmail.com + kkgt6019@gmail.com as test users, then KK retries.
  Whether that console change was actually made is a human-side fact no
  dispatch can observe; the next signal will be a `kkgt*` line in
  `podman logs oauth2-proxy-music` on idc02.
- New noise today: two `GET /oauth2/callback` **500 "invalid length"**
  at 06:49:49 + 06:55:03 with UA `Mozilla/5.0 (compatible)` plus
  `/rest/ping.view` 200s — pattern matches an uptime/security scanner,
  not a browser login attempt. Not KK.
- oauth2-proxy-viz logs: still **zero real-user entries ever** — the
  post-auth /viz page has never been consumer-proven.

## spec_coverage

```yaml
spec_coverage:
  - item: "Google OAuth client created (Web application, redirect to oauth2 callback)"
    status: done
    note: "client 517766007004-cnrv96... live; / -> 302 to accounts.google.com with correct redirect_uri on both musics.* and photos.*"
  - item: "oauth2-proxy deployed on idc02 edge, Google provider, email allowlist"
    status: done
    note: "oauth2-proxy-{music,viz,photos} Up 3 days; Tony authed session 12-28 proves allowlist works for tony; kk test-user add is Tony's console action (answered 12-28)"
  - item: "DNS: photos/musics.surf-thailand.com CNAME -> edge.surf-thailand.com proxied"
    status: done
    note: "both hostnames resolve through Cloudflare to the edge (cf-ray headers present); converged 2026-12-22"
  - item: "Caddy/edge route -> oauth2-proxy -> tony-dell:4533 Navidrome; viz -> :8322"
    status: done
    note: "music :4180->:4533 skip-auth ^/rest/, viz :4181 proxy-prefix=/viz ->:8322; backends verified over tailnet this session"
  - item: "Navidrome root-of-host + subsonic auth as second layer"
    status: done
    note: "/rest/* publicly reachable, navidrome answers real auth errors; web UI behind Google gate"
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live 2026-12-29 ~08:57 +07 on /, /viz/, photos.*"
  - item: "Verify: authed -> Navidrome loads"
    status: done
    note: "consumer-proven 2026-12-28: tonezzzz@gmail.com sessions incl. real audio stream; nothing newer since"
  - item: "Verify: Tempo adds https://<host> as server"
    status: partial
    note: "mechanism verified (public /rest/* Subsonic API, navidrome creds = second layer). Actual KK phone-side add unobservable; no kkgt* login in any log yet"
  - item: "Verify: viz player reachable"
    status: partial
    note: "gate verified (/viz/ ->302 Google, upstream serves KK Viz 200). Post-auth page load never consumer-proven — zero real-user viz log entries"
  - item: "DONE WHEN: KK opens URL on mobile data -> login -> music"
    status: not-done
    note: "purely human step: KK must complete Google sign-in (needs her gmails as consent-screen test users). All infra on our side verified ready; tracked on this card + spec-gap card"
```

## Board state

- No new request raised — the spec-gap card already carries
  `verify-remainder-is-machine-verified-una-091db6` asking Tony whether to
  close-with-tracking vs keep-open; re-raising would duplicate.
- Parent card stays `doing`/review pending KK's first login.

## How to verify

```
curl -sI https://musics.surf-thailand.com/                 # 302 -> accounts.google.com
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=x&p=x&v=1.0&c=t&f=json'  # navidrome 0.65.0 auth error
ssh idc02 'podman logs --since 24h oauth2-proxy-music | grep kkgt'   # KK's first login appears here
```

## Lessons

- `GET /oauth2/callback` 500 "invalid length" + `Mozilla/5.0 (compatible)`
  UA is scanner noise, not a failed human login — don't chase it as a
  KK-retry signal; real retries show a browser UA and a 302-to-Google
  chain in the same log window.
- This card has now had 5 verify dispatches; each burns a lane for a
  one-line log grep. The spec-gap card's pending request (close +
  track the human step) is the right exit — until Tony answers, expect
  more no-op verify passes.
- photos.surf-thailand.com is Immich's hostname now (302 -> Google,
  oauth2-proxy-photos -> con01:2283); anything referencing "photos.* ->
  Navidrome" in old spec text is stale — musics.* is the music edge.
