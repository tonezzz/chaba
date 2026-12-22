# Dispatch outcome — ada-hub DONE-WHEN final re-verification (spec-gap-of-spec-gap-spec-gap-spec-gap chain, middle card)

**Card:** ada-hub-persona-media-pwa-spec-gap-spec-gap
**Branch:** dispatch/25691222-170314-remainder-of-ada-hub-persona-m · runner tony-dell
**Scope:** ONLY the uncovered item — `DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source`. P0–P4 already merged; not redone.
**Trail:** docs/ssot/jobs/ada/2026-12-22-ada-hub-donewhen-acceptance.yml (acceptance record, written by dispatch 20261222-154500)

## What this dispatch did

No code changes — confirmation pass. The DONE WHEN item was already
satisfied before this dispatch started:

- Board request `done-when-needs-your-hands-on-pass-every-024dd6` on this
  card was **answered by Tony at 2026-12-22 15:35 +07**: "Verified — all
  flows work on my devices" (selected option). That IS the literal
  phone+macbook acceptance: open /apps/ada/, switch personas, play a KK
  track with viz, browse Immich recents.
- Dispatch 20261222-154500 recorded the acceptance, re-checked live
  edges ~15:50, stamped spec_verified, and its card
  (`-spec-gap-spec-gap-spec-gap`) auto-closed `done` at 16:12.
- This card was re-queued at 16:03 (before that close propagated) and
  dispatched again at 17:03 — so this run is a regression re-check +
  outcome record, nothing more.

## Fresh live re-verification (~17:05 +07, all tailnet)

- `tony-dell /apps/ada/` → 200; `app.js` 26024B + `voice.js` 25906B
  (post-P4 build still serving); `idc02 /apps/ada/` → 200.
- Persona surface on idc03: `/api/health` + `/api/auth/status` → 200 ×3
  (ada-tony, ada-michael, ada-kk). tony-dell edge still 404s
  `/apps/ha/ada-kk` — known OPS-3014 stale Caddyfile inode, **non-fatal**:
  the hub's persona bases are absolute `https://idc03...` URLs
  (health ping, chat iframe, ws dial all go direct to idc03), so the
  missing same-origin route only skips an optional REST preflight.
- ws auth enforcement: no-key handshake → **HTTP 403** on
  `/apps/ha/ada-tony/ws` (curl --http1.1; h2 drops Upgrade headers →
  404, not a regression). Positive handshake + full session was proven
  twice earlier today (135502 live probe, 144442 ws probe).
- Music: navidrome Subsonic API alive via edge (auth-gated error =
  upstream responding); full album→206-stream→cover→search flow
  verified earlier today with real creds.
- Photos: `/apps/immich/api/server/ping` → pong; `search/metadata` and
  `/api/albums` → 401 without `x-api-key` — **correct**: the proxy is a
  plain reverse_proxy to con01:2283 and the key is device-entered into
  localStorage by design (no secrets in page source).
- Viz/cast: `/apps/viz/` → 200; `GET /api/input-bridge/viz-now` live —
  a KK track cast is currently assigned (stream URL + theme wave).

## Evidence chain for DONE WHEN

| Clause | Evidence |
|---|---|
| Tony opens /apps/ada/ on phone+macbook | Tony's board answer 15:35: "all flows work on my devices" |
| switches personas | same + `/api/health`+`/api/auth/status` 200 ×3 re-checked now |
| plays KK track with viz | same + navidrome/viz-now live re-checks (144442 full flow) |
| browses Immich recents | same + `/apps/immich` ping pong + 401-gated API re-checked now |
| all tailnet | every URL exercised is `*.taila0626a.ts.net` |
| no passwords in page source | 144442 grep of served source: 0 hits for real secret values; keys are localStorage-entered |

## Residuals (tracked elsewhere, not this card)

- `ada-kk` edge route 404 on tony-dell edge — OPS-3014 stale Caddyfile
  inode; container recreate pending on `web-srv-caddy-stale-bind-mount`
  (also warns: a caddy reload now would drop live `/apps/immich`).
- ada-kk Gemini provider cap (billing) — caveat noted in the request;
  Tony's "all flows work" answer is the acceptance of record.

spec_coverage:
  - item: "DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source"
    status: done
    note: "Tony answered the hands-on board request on THIS card 2026-12-22 15:35 +07: 'Verified — all flows work on my devices' (request done-when-needs-your-hands-on-pass-every-024dd6, status=answered). Fresh regression re-check this dispatch ~17:05 +07: hub 200 both edges (app.js 26024B/voice.js 25906B), persona health+auth-status 200 x3 on idc03, ws no-key 403, immich ping pong + key-gated API, viz 200 + live KK cast in viz-now, navidrome alive. No secrets in page source (144442 grep)."
  - item: "verification evidence — no regression since 15:50 acceptance re-check"
    status: done
    note: "all machine-checkable clauses re-verified live ~17:05 +07; only delta is known OPS-3014 ada-kk edge-route 404 on tony-dell (non-fatal, tracked)"

lessons:
  - "spec-gap chains can re-dispatch an already-answered card — check the card's requests[] status and sibling spec-gap cards' auto_close before doing work; this run was a pure regression re-check"
  - "curl WebSocket probes need --http1.1 — h2 silently drops Upgrade headers and returns a misleading 404 instead of the backend's 403"
  - "hub persona bases are absolute idc03 URLs, so a missing /apps/ha/<lane> route on the serving edge only skips the optional REST preflight — never a functional blocker for voice/chat/health"
