# Dispatch outcome — kk-music-public-edge-spec-gap (2026-12-29, verify pass 4)

## Result: verify-only — all machine-checkable hops re-verified live; human device step still pending KK

This spec-gap remainder covers one parent-spec item: "Verify: unauth ->
Google redirect; authed -> Navidrome; Tempo adds server; viz reachable".
Everything a dispatch can verify was re-checked live from tony-dell ->
public internet -> Cloudflare -> idc02 -> tailnet -> tony-dell backends
(2026-12-29 ~05:47-05:55 +07). No repo/config/infra changes — the whole
edge stack merged 2026-12-22 (`54f79ea0011` + follow-ups) and nothing
drifted. This branch carries only this outcome doc.

## Live verification this session

- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google with
  `redirect_uri=.../viz/oauth2/callback` — viz gate intact (handled by
  `oauth2-proxy-viz`, not the music proxy).
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  sibling edge, same fleet, also healthy).
- Following the musics auth URL -> Google `signin/identifier`
  (GeneralOAuthLite) — OAuth client + redirect URI valid, no
  `redirect_uri_mismatch`.
- `GET /rest/ping.view?u=x&p=x...` through the public URL -> **200**
  navidrome 0.65.0 JSON `Wrong username or password` — the `/rest/*`
  skip-auth route Subsonic/Tempo clients need is alive (navidrome creds
  are the second layer, no Google involved).
- Tailnet/local backends on tony-dell: navidrome :4533 (302->/app),
  kk-viz :8322 (**200, serves "KK Viz" HTML player**), rclone-serve :8321
  (200).
- idc02: `oauth2-proxy-music`/`-viz`/`-photos` all Up 3 days. Config
  re-confirmed via inspect: music :4180 -> tony-dell:4533
  `--skip-auth-route=^/rest/`; viz :4181 `--proxy-prefix=/viz` ->
  tony-dell:8322; photos :4182 -> con01 Immich :2283 `--skip-auth-route=^/api/`.

## NEW consumer proof since last verify (2026-12-26 pass 3)

- **authed -> Navidrome re-proven with real playback**:
  `oauth2-proxy-music` logs show `tonezzzz@gmail.com` authed sessions
  2026-12-28 13:36-17:35 +07 — `/app/` UI, cover art, getAlbumInfo, and
  `getTranscodeStream` **206 streaming ~1 MB audio** at 13:36:08;
  navidrome journal independently logs `Streaming file ... title="Neon
  Hymn" user=tonezzzz@gmail.com` at the same second. This is real music
  played through the public edge, not a health check.
- A Mac Chrome hit `musics.*/` at 2026-12-29 01:34 (+07), got 302->Google,
  but **no `/oauth2/callback` ever arrived** in surviving proxy logs —
  login not completed (tab closed or still consent-blocked). Worth
  watching: if this was KK/Tony retrying after the 12-28 21:02
  test-user answer, the Google-side block may persist.
- `oauth2-proxy-viz` logs: **zero real-user entries ever** in the
  surviving window (only curl probes). The /viz post-auth page load has
  never been consumer-proven.
- No `kkgt*` identity appears in ANY proxy log since 12-26 — KK has not
  completed a Google login yet. Her two gmails were to be added as
  consent-screen test users per Tony's 12-28 21:02 answer; whether that
  was done + whether she retried is a human-side fact.

## spec_coverage

```yaml
spec_coverage:
  - item: "Verify: unauth -> Google redirect"
    status: done
    note: "re-verified live 2026-12-29 05:47 +07: musics.*/ ->302 Google (correct client_id+redirect_uri), musics.*/viz/ ->302 (/viz/oauth2/callback), photos.*/ ->302; Google chain resolves to signin/identifier, no mismatch"
  - item: "Verify: authed -> Navidrome"
    status: done
    note: "consumer-proven 2026-12-28: tonezzzz@gmail.com sessions 13:36-17:35 incl getTranscodeStream 206 audio + navidrome 'Streaming file Neon Hymn' journal entry — real playback through public edge"
  - item: "Verify: Tempo adds server"
    status: partial
    note: "mechanism fully verified: /rest/* bypass -> navidrome 0.65.0 Subsonic API answers publicly with proper auth errors (Tempo needs no Google, just navidrome creds). Actual 'KK added it in Tempo' is a phone-side step no dispatch can observe; no kkgt* identity in any log yet"
  - item: "Verify: viz reachable"
    status: partial
    note: "gate verified: /viz/ ->302 Google via oauth2-proxy-viz :4181, upstream kk-viz :8322 serves KK Viz HTML 200. Post-auth viz page load never consumer-proven — zero real-user entries in oauth2-proxy-viz logs"
```

## Board request raised

`verify-remainder-is-machine-verified-una-091db6` on this card — asks
Tony to pick: (★ recommended) close with KK's device confirmation
tracked on parent `kk-music-public-edge` (already in review awaiting
her retry), keep open until KK confirms, or mark all done if she
already has. This prevents a futile gen=2 spec-gap dispatch for a
purely human step.

## How to verify

```
curl -sI https://musics.surf-thailand.com/            # 302 -> accounts.google.com
curl -sI https://musics.surf-thailand.com/viz/        # 302 -> .../viz/oauth2/callback
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=x&p=x&v=1.0&c=t&f=json'  # navidrome 0.65.0 auth error
ssh idc02 'podman logs --since 24h oauth2-proxy-music | grep -v getNowPlaying | tail'  # consumer proof
ssh tony-dell 'journalctl --user -u navidrome -n 50 --no-pager'  # streams/errors
```

## Lessons

- Spec-gap "verify" items that bundle machine checks with a human phone
  step can never fully close via dispatch — verify everything else,
  declare partial, and raise a clickable request offering "close +
  track the human step on the parent card" to stop gen=N remainder loops.
- oauth2-proxy-music logs ARE the consumer-proof source: authenticated
  requests log the email; navidrome's journal (`Streaming file ...
  user=`) independently confirms real playback — cross-check both when
  judging "authed -> app works".
- `podman logs --since` windows on idc02 only survive the current
  container instance (~3 days, "Up 3 days") — KK's 12-26 failed callback
  is already gone from music logs; older consumer evidence must come
  from card comms, not logs.
- The 01:34 Mac-Chrome 302 with no following `/oauth2/callback` is the
  same signature as KK's 12-26 failure (Google never redirects back) —
  if it recurs after the consent-screen test-user fix, the OAuth client
  publishing status is still the suspect.
