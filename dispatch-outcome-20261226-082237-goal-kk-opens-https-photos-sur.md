# Dispatch outcome — kk-music-public-edge (verify pass 3 + KK failure diagnosis)

## What changed

No repo/config changes — verify + diagnose dispatch. Live checks from the
public internet and idc02 container logs (2026-12-26 ~08:25 +07).

## Verified live this session

- `https://musics.surf-thailand.com/` → **302 → accounts.google.com**
  (client `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom`, correct
  `redirect_uri=.../oauth2/callback`).
- `https://musics.surf-thailand.com/viz/` → **302 → Google** with
  `/viz/oauth2/callback` (viz gate intact).
- `https://musics.surf-thailand.com/rest/ping.view` → **200 navidrome
  0.65.0** JSON/XML (`openSubsonic`, proper auth-error for bad creds) —
  the `/rest/*` skip-auth route Subsonic/Tempo clients need is alive.
- Tailnet backends from tony-omen: navidrome :4533, kk-viz :8322,
  rclone-serve :8321 all **HTTP 200**.
- idc02: `oauth2-proxy-music`, `oauth2-proxy-viz`, `oauth2-proxy-photos`
  all Up 13h; allowlist `~/.config/oauth2-proxy/emails.txt` =
  tonezzzz + kkgtaday24 + kkgt6019 (all gmail.com, matches
  `EMAIL_DOMAINS=gmail.com`).

## Key finding — consumer-proof from proxy logs

- **Authed → Navidrome PROVEN**: `tonezzzz@gmail.com` held a full
  authenticated session through the gate 2026-12-25 19:35→23:32 —
  `/app/`, cover art, `/api/*`, `getNowPlaying` polling every 2 min.
  Not just a health check; real UI usage over the public edge.
- **KK's real-device attempt FAILED (2026-12-26 06:48 +07)**: Android
  Chrome hit `/oauth2/callback?iss=https://accounts.google.com` with
  **no `code`/`state`** → oauth2-proxy 500 (known upstream quirk —
  malformed-state returns 500 in v7.12.0, PR oauth2-proxy#3453 still
  open). Her retry at 06:50:23 got a fresh 302 to Google, and **no
  callback ever arrived afterwards** — Google never redirected back.
  Leading hypothesis: OAuth consent screen publishing status = Testing
  (non-test-users get "Access blocked" at Google and no redirect ever
  fires — matches the symptom exactly). Raised board request
  `kk-tried-https-musics-surf-thailand-com-b2b28c` asking Tony to check
  the consent screen + KK's test-user status.
- viz proxy logs show no real-user attempts yet (only curl checks).

## Important shortcut for KK

The Subsonic/Tempo path needs **no Google login at all** — `/rest/*`
bypasses oauth2-proxy by design (navidrome creds are the second layer).
KK can add `https://musics.surf-thailand.com` as a server in Tempo
**today** with her navidrome username/password. Only the web UI and
/viz player are Google-gated.

## Spec coverage

```yaml
spec_coverage:
  - item: "Google OAuth client (Web app) + redirect URI"
    status: done
    note: "Client 517766007004-cnrv96... live; Tony completed full Google login + Navidrome UI session 12-25 (proxy logs)."
  - item: "oauth2-proxy on idc02 edge, Google provider, email allowlist"
    status: done
    note: "3 quadlets Up 13h; emails.txt = tony + 2 kk gmails; 302->Google verified on / and /viz/ today."
  - item: "DNS CNAME musics.surf-thailand.com -> edge.surf-thailand.com proxied"
    status: done
    note: "dns-records.surf-thailand.yml:43; resolves and serves HTTPS (hostname is musics.*, not photos.* — spec drift noted 12-22)."
  - item: "Caddy edge route -> oauth2-proxy -> tony-dell:4533 (+ /viz -> :8322)"
    status: done
    note: "ansible/files/idc02/caddy/Caddyfile site block live; upstreams :4533/:8322 return 200 over tailnet."
  - item: "Navidrome ND_BASEURL / trusted proxies / subsonic second layer"
    status: done
    note: "Root-of-host, no subpath; /rest/* bypass verified — ping.view returns proper navidrome auth errors."
  - item: "Verify: unauth -> Google redirect; authed -> Navidrome; Tempo adds server; viz reachable"
    status: partial
    note: "unauth->Google + authed->Navidrome (Tony session) + API bypass all verified. KK's own login FAILED at Google (no callback returned — likely consent-screen Testing mode; board request raised). Tempo in-app add and viz page load still need a successful KK/allowlisted login."
```

## DONE WHEN status

**Not met yet** — hinges on KK completing one Google login. Two
unblocked paths: (a) Tony checks/fixes the OAuth consent screen
(request `kk-tried-https-musics-surf-thailand-com-b2b28c`), then KK
retries; (b) KK uses Tempo with navidrome creds via the `/rest/*`
bypass — works immediately, no Google needed.

## How to verify

```
curl -sI https://musics.surf-thailand.com/            # 302 -> accounts.google.com
curl -s 'https://musics.surf-thailand.com/rest/ping.view?u=x&p=x&v=1.0&c=t&f=json'  # navidrome JSON
ssh idc02 'podman logs --tail 20 oauth2-proxy-music' # watch for KK's next attempt
```

## Lessons

- A callback hit of `/oauth2/callback?iss=https://accounts.google.com`
  with no code/state means Google redirected WITHOUT completing auth —
  check the OAuth consent screen publishing status before blaming
  oauth2-proxy (its 500 on malformed state is cosmetic; upstream fix
  oauth2-proxy#3453 still open).
- `podman logs oauth2-proxy-*` on idc02 is the consumer-proof source
  for "did a real user get in" — authenticated requests log the email.
- `/rest/*` skip-auth means Tempo/Subsonic clients never touch Google —
  always offer that path when the Google gate blocks the web UI.
