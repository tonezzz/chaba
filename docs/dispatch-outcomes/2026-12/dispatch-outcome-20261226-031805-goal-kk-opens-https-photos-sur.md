# Dispatch outcome — kk-music-public-edge (verify-only)

## What changed

Nothing in the repo — this was a **verify-only dispatch**. The full
implementation already shipped 2026-12-22 and is merged to master
(commit `54f79ea0011` "edge: musics+photos public hostnames via
oauth2-proxy Google gate", plus follow-up `b2c58660637` /
`683c2d81e6f`). Working tree clean; zero commits this session.

Live re-verification from the public internet (2026-12-26 ~03:18 +07):

- `https://musics.surf-thailand.com/` → **302 → accounts.google.com**
  with client_id `517766007004-cnrv96the19gfjn00dm9t3v7e32scdom` and
  correct `redirect_uri=https://musics.surf-thailand.com/oauth2/callback`.
- `https://musics.surf-thailand.com/viz/` → **302 → Google** with
  proxy-prefix callback `/viz/oauth2/callback` (kk-viz gate).
- Following the Google auth URL → **200 Google sign-in page** ("Sign
  in", GeneralOAuthLite flow) — no `redirect_uri_mismatch`, so the
  OAuth client + registered redirect URIs are valid.
- `https://musics.surf-thailand.com/rest/ping.view` → **200 XML from
  Navidrome 0.65.0** (`type="navidrome"`, `openSubsonic="true"`) —
  the Subsonic API bypass route works, which is what Tempo/Subsonic
  clients need.
- `https://photos.surf-thailand.com/` (Immich sibling) → **302 →
  Google** with its own callback — sibling card's edge also live.

Board actions this session:

- Stamped `spec_verified: 2026-12-26` via `POST /card-set` (the field
  the schema-guard comms had been asking for; re-verified live today).
- Posted verify-only status comms to the card.

## Spec coverage

```yaml
spec_coverage:
  - item: "Google OAuth client (Web app) + redirect URI"
    status: done
    note: "Client 517766007004-cnrv96... exists (created by Tony 2026-12-22); Google sign-in page loads 200 with no redirect_uri_mismatch — verified live today."
  - item: "oauth2-proxy on idc02 edge, Google provider, email allowlist"
    status: done
    note: "3 quadlets live since 2026-12-22 (stacks/idc02/oauth2-proxy/); 302->Google observed on musics/ and musics/viz/ from public internet."
  - item: "DNS CNAME musics.surf-thailand.com -> edge.surf-thailand.com proxied"
    status: done
    note: "Record in ansible/inventory/cloudflare/dns-records.surf-thailand.yml:43; converged 2026-12-22; resolves + serves HTTPS today. NOTE: spec says photos.* but the 2026-12-22 deploy split hostnames — musics.* = Navidrome/kk-viz, photos.* = Immich (see drift note)."
  - item: "Caddy edge route -> oauth2-proxy -> tony-dell:4533 (+ /viz -> :8322)"
    status: done
    note: "ansible/files/idc02/caddy/Caddyfile site blocks present; Navidrome 0.65.0 answers through /rest/ping.view bypass."
  - item: "Navidrome ND_BASEURL / trusted proxies / subsonic second layer"
    status: done
    note: "Root-of-host deployment (no subpath) — ND_BASEURL not needed; subsonic auth verified as second layer (ping.view returns proper navidrome auth errors)."
  - item: "Verify: unauth -> Google redirect; authed -> Navidrome; Tempo adds server; viz reachable"
    status: partial
    note: "Unauth->Google and API-bypass verified live. Authed-session checks (Navidrome UI load, Tempo add, KK's real phone login on mobile data) require a human Google login — cannot be completed from a dispatch. This is the only remaining DONE-WHEN gap."
```

## How to verify

```
curl -sI https://musics.surf-thailand.com/          # expect 302 -> accounts.google.com
curl -s  "https://musics.surf-thailand.com/rest/ping.view?u=x&p=x&v=1.0&c=t&f=json"  # navidrome JSON error = API alive
```

Remaining human step: KK (or Tony) opens
`https://musics.surf-thailand.com/` on mobile data, completes Google
login with an allowlisted account (tony + kk gtaday/gt6019 gmails),
confirms Navidrome loads; optionally adds the URL as a server in
Tempo/Subsonic.

## Lessons

- `/card-set` requires a `reason` field — routing edits are audited;
  bare `{set:{...}}` returns `{"error": "reason required"}`.
- Card spec hostname drift is real: spec says `photos.surf-thailand.com`
  for Navidrome but the deployed split is `musics.*` = Navidrome/kk-viz,
  `photos.*` = Immich. Treat spec hostname as stale; verify against
  dns-records + Caddyfile before acting.
