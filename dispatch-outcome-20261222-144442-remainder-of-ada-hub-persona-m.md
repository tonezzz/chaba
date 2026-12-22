# Dispatch outcome — ada-hub DONE-WHEN verification sweep (spec-gap-of-spec-gap)

**Card:** ada-hub-persona-media-pwa-spec-gap-spec-gap (chain: ada-hub-persona-media-pwa → -spec-gap → this)
**Branch:** dispatch/20261222-144442-remainder-of-ada-hub-persona-m · runner con01
**Scope:** ONLY the uncovered item — `DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source`. P0–P4 already merged; not redone.
**Trail:** docs/ssot/jobs/ada/2026-12-22-ada-hub-donewhen-verify.yml

## What this dispatch did

No code changes were needed — the remaining spec item is a verification/acceptance gate. This session re-verified **every machine-checkable clause of DONE WHEN against the live edges** after the P4 merge propagated (tony-dell mirror sync fired 15:04 +07; idc02 web-srv-sync had already landed the build at 14:49), isolated the two real residuals, and raised a board request for Tony's literal device pass.

## Live verification evidence (all on tailnet, 2026-12-22 ~15:00 +07)

- **Hub serving new build on canonical edge** — `https://tony-dell.taila0626a.ts.net/apps/ada/` → 200; index.html references `app.js` + `voice.js`; app.js 26024B / voice.js 25906B (post-merge sizes); `/apps/viz/app.js` carries the `crossOrigin="anonymous"` fix. idc02 edge serves the identical new build.
- **Switches personas** — all three persona backends healthy on idc03 (`/api/health`, PWA `/`, `chat.html` → 200 ×3, incl. ada-kk). Persona cards + voice chips + `selectPersona`/`voicePersonaChanged` handoff code reviewed; ws probe on idc03: **no-key → HTTP 403 on all 3 lanes; admin key → OPEN + `ready`/session on tony + michael** (kk opens then `provider_cap` — see findings).
- **Plays KK track with viz** — navidrome full client path verified via edge with real creds (never printed): `getAlbumList2` 15 albums → `getAlbum` 9 songs → `stream.view` Range = **206 audio/x-wav** → `getCoverArt` 200 png → `search3` matches. `stream.view` emits `access-control-allow-origin: *` + OPTIONS preflight 200 (cross-origin viz fetch OK). `/apps/viz/` 200; input-bridge `GET /api/input-bridge/viz-now` live on both edges (a KK cast is currently assigned). Cast POST contract verified by prior dispatch — deliberately not re-POSTed (would mutate live cast state).
- **Browses Immich recents** — `POST /apps/immich/api/search/metadata` via tony-dell edge returns real recents (IMG_9901.JPG 2026-12-20 …); `GET /api/albums` → 44 albums; thumbnail → 200 image/webp; ping → pong. (idc02 edge 404s this route — OPS-3014, below.)
- **No passwords in page source** — grep'd the served-source trees for the ACTUAL secret values: navidrome password 0 hits, derived `t=` token 0, `IMMICH_API_KEY` 0, all three lane `ADA_API_KEY`s 0. Only long literal is the intentional silent-WAV cast-off data-URI.
- **All tailnet** — every URL exercised is `*.taila0626a.ts.net`; no public edge involved (public-edge cards remain backlog by design).

## Findings (real, carded/flagged)

1. **tony-dell web container now has the OPS-3014 stale-bind-mount hazard too.** Its `/etc/caddy/Caddyfile` is a single-file bind mount of the mirror checkout; the 15:04 pull replaced the inode, so the container serves the 12:04 +07 file (0 `ada-kk`, 0 `immich` on disk) while the **running** config (admin :2018) still has immich (loaded pre-divergence) but not ada-kk. Consequences: `/apps/ha/ada-kk` → 404 on tony-dell edge (non-fatal — voice ws dials idc03 directly; only REST preflight 404s), and **any `caddy reload` in-container would now drop live `/apps/immich`**. Flagged with evidence on `web-srv-caddy-stale-bind-mount`; container recreate needed on BOTH dell + idc02 before the next reload.
2. **ada-kk voice lane is provider-capped.** ws opens with a valid key then emits `{type:error, stage:provider_connect, code:provider_cap}` — "Gemini project for lane 'kk' is over its monthly billing cap", latched 2026-12-22T14:51. Known kk-ha degraded-mode pattern (`docs/kb/member-lane-degraded-mode.md`); hub routing unaffected, voice.js surfaces the error frame. Tony should expect Kaewta *voice* to fail until the lane's Gemini budget is topped up.
3. **DONE WHEN's literal pass needs Tony.** Phone+macbook + his issued per-persona keys (single-device TOFU binding) can't be exercised headlessly. Board request raised on this card (~15:05 +07) with options; unanswered at write time.

## How to verify

1. `curl -s https://tony-dell.taila0626a.ts.net/apps/ada/app.js | wc -c` → 26024 (new build live).
2. `curl -s https://tony-dell.taila0626a.ts.net/apps/immich/api/server/ping` → `{"res":"pong"}`.
3. On phone+macbook: open `https://tony-dell.taila0626a.ts.net/apps/ada/` → tabs Voice|Chat|Music|Photos|Personas; Personas → select each (health dots green); Music → enter kk Navidrome password once → play a track → 🎆 viz opens `/apps/viz/`; Photos → enter Immich API key once → recents grid. Voice tab needs a per-persona issued key (re-pair in persona PWA if bound elsewhere).

spec_coverage:
  - item: "DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source"
    status: partial
    note: "every machine-checkable clause verified LIVE on tony-dell edge post-sync (new build serving, 3 personas healthy + ws ready/403-auth, navidrome 206 stream + ACAO:*, immich recents/albums/thumbs via proxy, viz+cast endpoints live, 0 real-secret hits in source, all tailnet). Literal phone+macbook pass with Tony's issued keys remains — board request raised, unanswered at write time. Residuals: ada-kk edge route 404 (OPS-3014 stale Caddyfile inode, non-fatal), idc02 /apps/immich+ada-kk 404 (same card), ada-kk voice provider-capped (billing, known degraded-mode pattern)."
  - item: "verification evidence — hub build live on canonical edge"
    status: done
    note: "tony-dell /apps/ada/ serves post-merge app.js+voice.js after 15:04 mirror sync; idc02 already live since 14:49"
  - item: "verification evidence — persona switch surface"
    status: done
    note: "health/PWA/chat 200 x3 on idc03; ws handshake verified all lanes (403 no-key, ready+session with key); handoff code path reviewed"
  - item: "verification evidence — KK track + viz + cast"
    status: done
    note: "navidrome albums→songs→206 audio stream→cover→search all verified via edge; viz page + crossorigin live; input-bridge viz-now live both edges"
  - item: "verification evidence — Immich recents"
    status: done
    note: "search/metadata real assets + 44 albums + webp thumbs via /apps/immich proxy on tony-dell edge"
  - item: "verification evidence — no secrets in page source"
    status: done
    note: "actual secret values (navidrome pw+token, immich key, 3x ada keys) grep'd against source trees: 0 hits"

lessons:
  - "tony-dell edge :443 = tailscale serve -> 127.0.0.1:80 -> podman web container; its Caddyfile is a single-file bind mount that pins a stale inode on every atomic git replace — same OPS-3014 hazard as idc02, now confirmed live. Running config can diverge silently from disk; check `podman exec web grep` + admin :2018/config before reload."
  - "DONE-WHEN items requiring Tony's physical devices can't be self-verified — verify every machine-checkable clause live, raise the board request early, declare spec_coverage partial with the human remainder named."
  - "Gemini Live provider caps arrive as ws error frame {stage:provider_connect, code:provider_cap} AFTER a successful handshake — not a 403; per-lane env map: tony-ha/, michael-ha/ (unit ada-ai-kraut :8003), kk-ha/ backend.env."
  - "Subsonic stream.view emits ACAO:* and answers OPTIONS preflight — cross-origin viz/cast fetches work from any edge; always verify with an Origin header when auditing."
  - "Don't POST live cast/control endpoints during verification — input-bridge /viz mutates persisted viz-now.json; GET viz-now is the safe probe."
