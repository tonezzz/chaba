# Dispatch outcome — kk-music-public-edge (2026-12-30 ~06:30 +07, verify pass 10)

## Result: verify-only — edge stack healthy after idc02 reboot; remainder is still KK's first Google login

Same goal re-dispatched ("KK opens https://photos.surf-thailand.com").
Standing correction (card comms 2026-12-22 10:03): the music hostname is
**musics.surf-thailand.com** — photos.* serves the Immich sibling edge.
This dispatch changed nothing; all machine-checkable items re-verified
live (~06:29-06:33 +07) from idc02 itself.

## Live verification this session

- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google via
  `.../viz/oauth2/callback` (oauth2-proxy-viz).
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  sibling, same client).
- **idc02 rebooted 2026-12-29 22:18 +07** (kernel 6.8.0-163). All three
  quadlets (`oauth2-proxy-{music,viz,photos}`) auto-restarted cleanly —
  **Up 8 hours**, config re-loaded from emails.txt, upstream mappings
  intact. No post-reboot drift.
- `/rest/*` skip-auth through public edge:
  - bad creds -> navidrome 0.65.0 error 40 (alive).
  - embedded viz token pulled live from
    `http://tony-dell.taila0626a.ts.net:8322/` (`t=b28c0337...`):
    `ping.view` -> **status ok**.
- Tailnet backends from idc02: navidrome :4533 (302->/app), kk-viz :8322
  (200), rclone-serve :8321 (200).
- Navidrome library on tony-dell: `media_file` 60 rows + `album` 15 rows,
  **missing=0** — the 2026-12-29 rescan fix still holds.
- Post-reboot proxy logs (~8h window): **no `kkgt*` identity has ever
  completed a login**. Only scanner noise (`/oauth2/callback` 500
  "invalid length", UA `Mozilla/5.0 (compatible)`) plus a few real-browser
  hits on `/` (Mac Chrome x4, Linux-aarch64 Chrome x1, 01:20-02:30 +07)
  that all got 302->Google but **no `/oauth2/callback` ever arrived** —
  same consent-screen-blocked pattern as KK's 12-26 attempt, though these
  UAs look like Tony's machines, not KK's phone.
- Viz proxy: still **zero real-user entries ever**.
- No `answers.jsonl` lines this run.

## spec_coverage

```yaml
spec_coverage:
  - item: "Google OAuth client created (Web application, redirect to oauth2 callback)"
    status: done
    note: "client 517766007004-cnrv96... live; / -> 302 accounts.google.com with correct redirect_uri on musics.* and photos.*"
  - item: "oauth2-proxy deployed on idc02 edge, Google provider, email allowlist"
    status: done
    note: "oauth2-proxy-{music,viz,photos} auto-recovered cleanly after idc02 reboot 22:18; allowlist proven by prior Tony sessions"
  - item: "DNS: hostname CNAME -> edge.surf-thailand.com proxied"
    status: done
    note: "musics.* + photos.* resolve via Cloudflare to edge; 302s carry full cf->caddy->oauth2-proxy chain"
  - item: "Caddy/edge route -> oauth2-proxy -> tony-dell:4533 Navidrome; viz -> :8322"
    status: done
    note: "gates re-verified 302 this pass; /rest/* bypass + viz proxy-prefix intact post-reboot"
  - item: "Navidrome root-of-host + subsonic auth as second layer"
    status: done
    note: "/rest/* publicly reachable; bad creds -> error 40, embedded kk token -> ping ok"
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live 2026-12-30 ~06:29 +07 on /, /viz/, photos.*"
  - item: "Verify: authed -> Navidrome loads"
    status: done
    note: "consumer-proven 2026-12-28 tonezzzz session incl. audio stream; nothing newer"
  - item: "Verify: Tempo adds https://<host> as server"
    status: partial
    note: "server side fully verified (public /rest/* Subsonic API live). KK's literal phone-side add is a human step; no kkgt* login yet"
  - item: "Verify: viz player reachable"
    status: partial
    note: "every machine-checkable hop verified (gate 302, upstream 200, embedded token works). Post-auth page load never consumer-proven — zero real-user viz log entries"
  - item: "DONE WHEN: KK opens URL on mobile data -> login -> music"
    status: not-done
    note: "purely human step: KK must complete Google sign-in (needs her gmails as consent-screen test users). All infra verified ready; tracked on this card + spec-gap card"
```

## Board state

- Posted progress + this summary as card comms.
- No new request raised — the close-vs-keep-open decision was already
  answered by Tony (2026-12-29 spec-gap request: close, KK device
  confirmation stays tracked on this parent card).
- Card stays in review pending KK's first login.

## How to verify

```
curl -sI https://musics.surf-thailand.com/ | grep -i location   # -> accounts.google.com .../oauth2/callback
curl -sI https://musics.surf-thailand.com/viz/ | grep -i location # -> .../viz/oauth2/callback
curl -s "https://musics.surf-thailand.com/rest/ping.view?u=kk&t=<token>&v=1.16.1&c=x&s=801e7a"
ssh idc02 'podman logs oauth2-proxy-music | grep kkgt'   # KK's first login shows here
```

## lessons:

- idc02 rebooted 2026-12-29 22:18 +07; all three oauth2-proxy quadlets auto-recovered with zero intervention — the quadlet setup survived a real host reboot, which is the strongest deploy-durability proof yet.
- After a host reboot, `podman logs` windows reset to container start — "96h" greps silently become "since boot"; note uptime before trusting log-absence claims.
- This card has now had 10 verify passes with identical results; the only remaining signal is a `kkgt*` line in `podman logs oauth2-proxy-music` on idc02. Consider throttling re-dispatch until that log line appears or Tony confirms KK retried.
