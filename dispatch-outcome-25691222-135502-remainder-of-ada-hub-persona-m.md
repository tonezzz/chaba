# Dispatch outcome — ada-hub-persona-media-pwa spec-gap remainder (P4)

**Card:** ada-hub-persona-media-pwa-spec-gap (parent: ada-hub-persona-media-pwa)
**Branch:** dispatch/25691222-135502-remainder-of-ada-hub-persona-m
**Commit:** ed81f34a2e3 — feat(ada-hub): P4 native ws voice client, persona handoff, screens cast
**Trail:** docs/ssot/jobs/ada/2026-12-22-ada-hub-p4-voice-cast.yml

## What changed

- **`stacks/web/public/apps/ada/voice.js` (new, ~600 lines)** — hub-native
  WebSocket voice client replacing the persona-PWA iframe. Speaks the
  ada-voice `/ws` protocol directly (ported from `ada-voice/pwa/app.js`):
  PCM16 16 kHz mic up, PCM16 24 kHz playback via AudioWorklet, JSON control
  events, local VAD `speech_started|stopped`, text turns `{type:"text"}`,
  reconnect backoff [1,2,5,10]s, wake lock, mic/sound toggles,
  speechSynthesis for bark/notify_voice. The socket dials the persona
  backend **directly** (`wss://idc03.../apps/ha/<lane>/ws?device_id=&api_key=`)
  so it works on any edge — ws has no CORS. REST preflight
  (`GET /api/auth/status`, `POST /api/auth/session`) runs same-origin via
  the edge persona routes; handshake rejection surfaces a per-persona
  unlock card. Per-persona keys in `localStorage ada_hub_voice_keys`,
  stable `ada_hub_device_id` for issued-key TOFU binding.
- **Cross-persona handoff** — persona chips on the Voice tab (and the
  Personas tab Select) call `voicePersonaChanged()`: drops the socket and
  reconnects to the newly active backend; each backend keeps its own
  session/memory (hub routes, never merges). Race-hardened with an
  attempt-tracking + generation counter so a switch mid-connect can't
  leave a zombie socket or a stale mic feeding the new session; audio
  init returns local handles committed to shared state only after the
  stale-check.
- **`index.html`** — Voice tab iframe removed; native UI (persona chips,
  unlock card, connect/mic/sound, status, transcript log, text input).
- **`app.js`** — voice iframe logic removed; `selectPersona` triggers the
  handoff; `NAV_BASE` made absolute (navidrome is tony-dell-web only);
  **now-playing → screens cast**: `📺` toggle + auto-cast on every track
  change POSTs `/api/input-bridge/viz {src: <absolute navidrome stream>,
  theme: spectrum}`; cast-off posts `{src: <silent-wav data-URI>,
  viz:false}` (the bridge requires src|tracks on every POST and has no
  clear semantic — verified in `input-bridge/server.mjs`).
- **`viz/app.js`** — `crossorigin=anonymous` on media elements so
  director-cast absolute cross-origin streams (navidrome `ACAO:*`) feed
  the analyser from any edge origin.
- **`ada-kk` edge route** — Kaewta's lane (:8007) existed on idc03 but no
  edge routed it (404 everywhere). Added to `ssot.routes.yml` +
  `stacks/web/Caddyfile` + regenerated `ansible/files/idc02/web-srv/
  Caddyfile` and `ansible/files/tony-omen/web/Caddyfile` via
  `render-routes.py --caddy`; `routes.json` regenerated (58 routes).
  The ws client dials idc03 directly so voice works regardless; the route
  makes REST preflight + PWA deep-links same-origin.
- **`ssot.apps.ada-hub.yml`** — updated to shipped P4 behavior.

## Verification

- `node --check` clean on app.js, voice.js, viz/app.js.
- `scripts/render-routes.py --check` — 58 routes, only pre-existing
  shadow warnings.
- **Live ws probe (real session):** `wss://idc03.taila0626a.ts.net/apps/
  ha/ada-tony/ws?device_id=&api_key=` with the env admin key → OPEN,
  `ready` event, then a `{type:"text"}` turn produced
  `response_started` → `assistant_transcript_delta` → binary PCM frames →
  `clear_audio`/`response_interrupted`/`response_started` — the exact
  event sequence voice.js handles. Unauthenticated handshake → HTTP 403
  both direct and via tony-dell edge.
- **input-bridge contract** read from `server.mjs` source on idc03:
  `POST /viz` requires `src|tracks`, `viz` is a boolean flag,
  `viz-now.json` persists until replaced; `GET /viz-now` currently
  populated (a KK track cast already live).
- **No secrets in page source** — navidrome password, Immich key, and
  per-persona Ada keys are all user-entered into localStorage at runtime.

## Residual / honest gaps

- DONE-WHEN (Tony on phone+macbook, persona switch, KK track with viz,
  Immich recents) needs a real browser + issued per-persona keys — I
  verified headlessly to the ws handshake/protocol level only. First
  live use TOFU-binds each stored key to the hub's `ada_hub_device_id`;
  a key already bound to the persona PWA on the same browser will be
  rejected (single-device binding is the ada-voice auth model) — the
  unlock card explains re-pair/mint.
- `ada-kk` route is committed but not live until merge + caddy reload on
  tony-dell (idc02 picks it up after the OPS-3014 container recreate).
  Voice still works meanwhile — the client dials idc03 directly; only
  REST preflight 404s (non-fatal by design).
- `client_noul` advisory shadow classifier (pwa/jev-client.js, ~135 MB
  model) intentionally not ported — server-side enforcer unchanged.

spec_coverage:
  - item: "P4 hub-native ws voice client (replace iframe)"
    status: done
    note: "voice.js implements full /ws protocol; live probe verified ready/text-turn/transcript/PCM-binary/response events end-to-end on ada-tony"
  - item: "cross-persona handoff"
    status: done
    note: "voicePersonaChanged drops+reconnects to newly active backend on persona switch; race-hardened (gen counter, attempt tracking, local-handle audio commit); live two-persona handoff awaits Tony's DONE-WHEN pass"
  - item: "now-playing -> viz/screens cast"
    status: done
    note: "pl-cast toggle + auto-cast POST /api/input-bridge/viz with absolute navidrome stream; cast-off sends silent-wav+viz:false (bridge requires src per POST — verified in server.mjs); viz/app.js crossorigin fix for cross-origin streams"
  - item: "DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source"
    status: partial
    note: "headless verification done (ws session live, routes validate, no secrets in source, cast contract verified); the literal phone+macbook pass requires Tony's issued keys + real browser — cannot be self-verified headlessly"
  - item: "supporting gap found: ada-kk edge route missing (Kaewta lane 404 on all edges)"
    status: done
    note: "route added to ssot.routes.yml + 3 Caddyfiles + routes.json regen; live after merge+caddy reload"

lessons:
  - "input-bridge POST /viz requires src|tracks on EVERY post and has no clear semantic — cast-off needs a real (silent) src + viz:false, not {viz:false} alone (400s)"
  - "ws handshake auth failures surface as onclose(1006)/!opened in browsers, not the server's 4401 — detect via pre-open close + /api/auth/status re-check"
  - "persona ws must dial the backend host directly (wss://idc03...), not the serving edge — works on any edge since ws has no CORS; REST preflight uses same-origin edge paths"
  - "issued-key device binding is single-device TOFU — a key shared between persona PWA and hub on one browser conflicts; each device needs its own issued key per persona"
  - "ssot-validate-all SECRETS_RE flags `api_key=<value>` inside prose — write `api_key=<key>` followed by whitespace, not `)`"
