# Dispatch outcome — kk-music-public-edge (2026-12-29 ~20:25 +07, verify pass 8)

## Result: verify-only — edge stack healthy, zero drift since spec-gap pass 7; remainder is still KK's first Google login

Same goal re-dispatched ("KK opens https://photos.surf-thailand.com").
Standing correction (card comms 2026-12-22 10:03): the music hostname is
**musics.surf-thailand.com** — photos.* serves the Immich sibling edge.
This dispatch changed nothing; all machine-checkable items re-verified
live (~20:17-20:22 +07).

## Live verification this session

- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google via
  `.../viz/oauth2/callback` (oauth2-proxy-viz).
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  sibling, same client).
- idc02: `oauth2-proxy-{music,viz,photos}` all **Up 4 days**.
- Subsonic API through public edge with the embedded viz creds
  (`u=kk&t=b28c0337...&s=801e7a` from `~/kk-viz/index.html` on tony-dell):
  `ping.view` -> status ok; `getAlbumList2 type=newest` -> real catalog
  (Half-Light by KK etc.) — the token refreshed in pass 7 still works.
- Library health: navidrome.db `media_file` 60 rows + `album` 15 rows all
  `missing=0` — the 15:30 full rescan holds, no regression.
- idc02 logs: **no `kkgt*` identity has ever completed a login** (checked
  `--since 96h`). Last real authed session remains `tonezzzz@gmail.com`
  2026-12-28 17:21-17:35 (+07, NavidromeUI now-playing polls). Viz proxy
  still has **zero real-user entries ever** — only curl/scanner 302s.
- No `answers.jsonl` lines this run.

## spec_coverage

```yaml
spec_coverage:
  - item: "Google OAuth client created (Web application, redirect to oauth2 callback)"
    status: done
    note: "client 517766007004-cnrv96... live; / -> 302 accounts.google.com with correct redirect_uri on musics.* and photos.*"
  - item: "oauth2-proxy deployed on idc02 edge, Google provider, email allowlist"
    status: done
    note: "oauth2-proxy-{music,viz,photos} Up 4 days; Tony authed sessions prove allowlist works; kk test-user add is Tony's console action"
  - item: "DNS: hostname CNAME -> edge.surf-thailand.com proxied"
    status: done
    note: "musics.* + photos.* resolve via Cloudflare to edge (cf-ray present); converged 2026-12-22"
  - item: "Caddy/edge route -> oauth2-proxy -> tony-dell:4533 Navidrome; viz -> :8322"
    status: done
    note: "music :4180->:4533 skip-auth ^/rest/, viz :4181 proxy-prefix=/viz ->:8322; gates re-verified 302 this pass"
  - item: "Navidrome root-of-host + subsonic auth as second layer"
    status: done
    note: "/rest/* publicly reachable; bad creds -> navidrome error 40, kk token -> real catalog"
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live 2026-12-29 ~20:17 +07 on /, /viz/, photos.*"
  - item: "Verify: authed -> Navidrome loads"
    status: done
    note: "consumer-proven 2026-12-28 tonezzzz session incl. now-playing API polls; nothing newer since"
  - item: "Verify: Tempo adds https://<host> as server"
    status: partial
    note: "server side fully verified (public /rest/* Subsonic API returns real catalog + auth). KK's literal phone-side add is a human step delegated to this parent card per Tony's 2026-12-29 spec-gap answer; no kkgt* login in any log yet"
  - item: "Verify: viz player reachable"
    status: partial
    note: "every machine-checkable hop verified (gate 302, upstream 200, embedded token works, list/stream/art return data). Post-auth page load never consumer-proven — zero real-user viz log entries"
  - item: "DONE WHEN: KK opens URL on mobile data -> login -> music"
    status: not-done
    note: "purely human step: KK must complete Google sign-in (needs her gmails as consent-screen test users). All infra verified ready; tracked on this card + spec-gap card"
```

## Board state

- Posted progress + this summary as card comms.
- No new request raised — the close-vs-keep-open decision was already
  answered by Tony (2026-12-29, spec-gap request
  `verify-remainder-...-091db6`: close, KK device confirmation stays
  tracked on this parent card).
- Card stays in review pending KK's first login.

## How to verify

```
curl -sI https://musics.surf-thailand.com/                  # 302 -> accounts.google.com
curl -sI https://musics.surf-thailand.com/viz/              # 302 -> .../viz/oauth2/callback
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=kk&t=<t>&s=801e7a&v=1.16.1&c=viz&f=json'  # status ok
ssh idc02 'podman logs --since 96h oauth2-proxy-music | grep kkgt'   # KK's first login appears here
ssh tony-dell 'sqlite3 ~/navidrome-data/navidrome.db "SELECT missing,count(*) FROM media_file GROUP BY missing"'  # expect 0|60
```

## Lessons

- `sqlite3 ~/navidrome-data/navidrome.db` on tony-dell is the quick
  missing-flag health check — `properties` is not the table name for
  scan state; just count `media_file.missing`.
- The viz embedded token lives in `~/kk-viz/index.html` as
  `u=kk&t=<md5>&s=801e7a` — grep it there rather than recomputing when
  you only need to test auth.
