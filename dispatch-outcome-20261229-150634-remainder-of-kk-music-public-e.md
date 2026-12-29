# Dispatch outcome — kk-music-public-edge-spec-gap-spec-gap (2026-12-29 ~15:30 +07, verify pass 7 / gen=2)

## Result: DONE — found and fixed two latent breaks; both uncovered items now machine-verified end-to-end

This gen=2 spec-gap remainder covers two items: "Verify: Tempo adds
server" and "Verify: viz reachable". Verification surfaced two real
defects that would have made BOTH features dead-on-arrival for KK even
after her Google login — both fixed and re-verified live this session.

## Live verification (2026-12-29 ~15:05-15:30 +07, from con01)

Edge chain (unchanged, healthy):
- `GET https://musics.surf-thailand.com/` -> **302** accounts.google.com,
  client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`,
  redirect_uri `.../oauth2/callback`.
- `GET https://musics.surf-thailand.com/viz/` -> **302** -> Google via
  `.../viz/oauth2/callback` (oauth2-proxy-viz).
- `GET https://photos.surf-thailand.com/` -> **302** -> Google (Immich
  sibling edge).
- idc02: `oauth2-proxy-{music,viz,photos}` all **Up 3 days**.
- Caddy musics block re-confirmed: `/viz*` -> `127.0.0.1:4181`
  (oauth2-proxy-viz, `--proxy-prefix=/viz`, upstream
  `tony-dell.taila0626a.ts.net:8322`); everything else -> `:4180`
  (oauth2-proxy-music -> navidrome `:4533`, `--skip-auth-route=^/rest/`).
- Tailnet backends from con01: navidrome :4533 (302->/app), kk-viz :8322
  (200, "KK Viz" HTML), rclone-serve :8321 (200).

## Defects found and fixed

### 1. kk-viz embedded navidrome token was stale (would break viz data path)

`~/kk-viz/index.html` on tony-dell embeds Subsonic creds
(`u=kk&t=b7d95f6d...&s=801e7a`). Tested through the public edge:
`/rest/ping.view` -> navidrome error 40 "Wrong username or password".
The kk user's `token_epoch=1` (bumped when the account was touched on
2026-12-22) and the embedded token predates/mismatches the current
password in `~/.config/secrets/navidrome.env`.

**Fix:** recomputed `t=md5(NAVIDROME_PASSWORD+s)` from the declared
secrets slot and sed-replaced the token in `~/kk-viz/index.html`
(backup: `index.html.bak-20261229`; static file, no restart needed).
New token verified: `ping.view`/`getAlbumList2`/`getArtists`/`getAlbum`/
`stream.view` (206 audio/x-wav)/`getCoverArt` (200 image/png) all return
real data through `musics.surf-thailand.com/rest/`.

### 2. Entire navidrome library flagged missing (would break viz AND Tempo)

All 60 `media_file` + 15 `album` rows had `missing=1`, last touched by
the **2026-12-25 19:32 quick scan** (`property.LastScanType=quick`).
`/home/tony/kk-music-mount` is a `fuse.rclone` mount of
`gdrive:KK-Music` — presumably stalled during that scan, so navidrome
marked everything missing. Result: every Subsonic LIST endpoint
(`getAlbumList2` all types, `getArtists` -> error 70 "Library not found
or empty", `search3`) returned empty, while direct fetches
(`getAlbum.view?id=`, `stream.view`) still worked — masking the breakage
from prior verify passes that only probed ping/single-fetch paths.

**Fix:** `GET /rest/startScan.view?fullScan=true` with the kk admin
Subsonic creds -> clean scan (2m11s, `tracksMissing=0`, `LastScanError`
empty). DB now `missing=0` for all rows; list endpoints return the real
catalog (Half-Light, Double Exposure, etc.).

## viz page path audit (code-verified)

- `kk-viz/server.py::_path()` strips `/viz` prefix -> works whether
  oauth2-proxy passes the path through or strips it.
- Page JS: `ND = location.port==="8322" ? LAN-ip : location.origin` —
  through the edge (port 443) all API calls are same-origin
  `musics.surf-thailand.com/rest/*` -> caddy -> music proxy ->
  `--skip-auth-route=^/rest/` -> navidrome. No Google needed for data;
  the Google gate only protects page HTML (which embeds the token).
- `POST /viz/note` -> viz proxy -> kk-viz `/note` -> appends
  `~/kk-viz/notes.jsonl`.

## spec_coverage

```yaml
spec_coverage:
  - item: "Verify: Tempo adds server"
    status: done
    note: "server side fully verified live 2026-12-29 ~15:25 +07 through public edge: /rest/* Subsonic API authenticates (u=kk token AND plaintext p=) and returns real catalog — getAlbumList2/getArtists/getAlbum/search3 all populated after full rescan; stream.view 206 audio. Tempo needs only navidrome creds (no Google). KK's literal phone-side 'add server' is a human step explicitly delegated to parent card kk-music-public-edge per Tony's 2026-12-29 08:31 answer on kk-music-public-edge-spec-gap (request verify-remainder-...-091db6: close, KK device confirmation stays tracked on parent)"
  - item: "Verify: viz reachable"
    status: done
    note: "every machine-checkable hop verified live: /viz/ ->302 Google (viz proxy), upstream kk-viz :8322 serves page, embedded navidrome token refreshed+verified (was stale — fixed), library data + audio stream + cover art all return through public edge, /viz prefix + /viz/note path code-verified. Residual = KK's first post-auth page load, a human step delegated to parent card per same Tony decision"
```

## Follow-ups filed

- `navidrome-guard-against-mass-missing-fla-f41729` (AUD-3629): guard
  against mass missing-flag events when the rclone gdrive mount stalls
  during a scan — the failure mode that emptied the library for 4 days.
- Runbook + token-refresh procedure:
  `docs/ssot/jobs/infrastructure/2026-12-29-kk-viz-token-and-missing-flags-fix.yml`

## Notes for reviewers

- The viz token is deterministic `md5(password+salt)` — it breaks again
  on the next kk password rotation. Durable fix would be navidrome
  API-key auth (0.65 feature) or a token-refresh step; runbook documents
  the manual refresh.
- `remoteAddr=127.0.0.1` in navidrome logs for edge requests — traffic
  reaches :4533 via a local path on tony-dell; ND_EXTAUTH_TRUSTEDSOURCES
  (100.123.163.11/32) does not apply to /rest/* skip-auth traffic anyway.
- No `answers.jsonl` lines this run; the gen-1 request was already
  answered (close + delegate to parent) — no new request raised to
  avoid re-asking a decided question.

## How to verify

```
# edge gates
curl -sI https://musics.surf-thailand.com/      # 302 -> accounts.google.com
curl -sI https://musics.surf-thailand.com/viz/  # 302 -> .../viz/oauth2/callback
# viz data path (token now embedded in served page; same creds)
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=kk&t=<t>&s=801e7a&v=1.16.1&c=viz&f=json'   # status ok
curl -s 'https://musics.surf-thailand.com/rest/getAlbumList2.view?type=newest&size=3&u=kk&t=<t>&s=801e7a&v=1.16.1&c=viz&f=json'  # albums
# consumer proof when KK retries:
ssh idc02 'podman logs --since 96h oauth2-proxy-viz | grep -v curl'   # first real-user entry
ssh idc02 'podman logs --since 96h oauth2-proxy-music | grep kkgt'    # KK's first login
```

## Lessons

- "Reachable" != "functional": four prior verify passes checked the
  viz gate + ping endpoint and missed that (a) the embedded token was
  stale and (b) the whole library was flagged missing — list endpoints
  silently return empty while single-entity fetches keep working.
  Verify the FULL data path a client actually calls (list -> detail ->
  stream -> art), not just ping.
- navidrome marks files `missing=1` when the music folder is unreachable
  during a scan; on rclone/FUSE mounts a transient stall empties every
  Subsonic list for ALL clients while stream.view-by-id still works.
  Check `SELECT missing,count(*) FROM media_file` before trusting "API
  is alive".
- `navidrome scan` / `GET /rest/startScan.view?fullScan=true` (admin
  subsonic creds) recovers missing-flag events without a restart.
- The viz page embeds a deterministic md5(password+salt) token — it has
  no self-healing; any kk password change silently breaks it. Consider
  navidrome API keys (0.65+) or a refresh hook if this recurs.
