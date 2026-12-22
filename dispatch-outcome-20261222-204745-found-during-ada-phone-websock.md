# Dispatch outcome — ada-ws-apikey-query-log-hygiene (SEC-2888)

Date: 2026-12-22 · Branch: `dispatch/20261222-204745-found-during-ada-phone-websock` · Commit: `3304752cbd9`

## What changed

Option (a) from the card spec — prefer the HttpOnly `ada_session` cookie for `/ws` auth — implemented across every ws client in this repo that was putting `api_key` in the query string. `auth.websocket_caller` already falls back to `SESSION_COOKIE`, so no backend change was needed; `device_id` stays in the query because `enforce_device` reads it from `ws.query_params` only (no header path exists).

Clients updated (all keep `api_key` as fallback where the cookie can't reach):

- `stacks/web/public/apps/ada/voice.js` (Ada Hub native voice client — the "app.js" in the spec): mints the session via the existing same-origin `POST /api/auth/session` preflight, then dials `wss://<edge>/apps/ha/<lane>/ws?device_id=…` **without** `api_key`; falls back to the direct `wss://idc03…/apps/ha/<lane>/ws?…&api_key=…` lane when the edge lacks the proxy or the session POST fails. Also fixed a latent bug: session POST non-401/403 failures (e.g. 404 on edges without `/apps/ha` proxy) no longer wipe the stored key — only real auth rejections (401/403) do.
- `stacks/tony-dell/ada-ha/www/ada-voice-card.js` + copies in `tony-ha/www/` and `idc03/kk-ha/www/` (byte-identical before and after): new `_sessionCookieOk()` mints `ada_session` scoped to the lane path, then the ws URL drops `api_key` on success. Same-origin `/ada-ws/<inst>/ws` candidate benefits; direct idc03 candidate keeps the key (cross-origin cookies can't reach it — no CORS on the backend).
- `stacks/tony-dell/ada-ha/www/ada-chat-card.js` + `tony-ha/www/` copy: same helper + same ws-URL change.
- `stacks/web/public/apps/roster/index.html` `probeLane()`: for `/apps/ha/*` lanes it now mints a session on the page origin and probes same-origin without `api_key` (this probe ran on every roster load/poll — a steady leak); any non-ready outcome falls through to the direct `api_key` probe. roster-shim lanes unchanged (no session endpoint, not uvicorn).
- `scripts/ada/webui-timing.py`, `scripts/devnest/ada_result_review.py` (`ada-ws` backend), `scripts/host/chaba-phone/ada-ws-spike.py`: mint session → `Cookie` header → ws with no `api_key`; api_key fallback preserved.

## Verified live (idc03, this session)

- `POST /apps/ha/ada-tony/api/auth/session` → 200 + `Set-Cookie: ada_session=…; Path=/apps/ha/ada-tony; SameSite=lax; Secure` through idc03 tailscale-serve AND idc02/tony-dell `/apps/ha` edges.
- Cookie-only ws handshake (`device_id` only, no `api_key`) → `101 Switching Protocols` on all three edges.
- `journalctl --user -u ada-ha-tony` shows `WebSocket /ws?device_id=dispatch-verify-2888&channel=web&mode=text" [accepted]` — **no api_key**. A control probe with a fake key shows query strings ARE logged (`api_key=ada-FAKEverify2888`), so the absence is meaningful.
- Note: curl needed `--http1.1` — HTTP/2 has no ws upgrade; got a misleading 404 before that.

## Residual leaks / follow-ups (honest scope)

- **`ada-webchat-card.js` lives in the ada-voice repo** (`pwa/cards/`) — out of this worktree's scope; sibling card `ada-voice-ws-api-key-leaks-into-uvicorn-2248c0` (SEC-3013, repo: ada-voice) owns the backend side (log redaction / header auth) and that card. The roster page's chat card still dials with `api_key` until SEC-3013 lands.
- **Fallback paths still carry `api_key`**: voice.js direct-idc03 candidate (edges without `/apps/ha` proxy — e.g. mn01 lacks ada-kk), HA card failover to the direct candidate, roster direct probe fallback, roster-shim lanes. These are deliberate resilience paths; SEC-3013's log redaction would cover them.
- **Journal history already contains live keys** — observed `api_key=ada-sQECK4…` (termux-spike device) in `ada-ha-tony` journal from today 19:07/19:47 +07. This fix stops NEW leaks; existing entries persist until journal rotation. SEC-3013 already calls for rotating the devin-spike key — the **termux-spike key (`~/ada-spike.key` on the phone) should be rotated too** since it's now confirmed in journal.
- **`device_id` cannot be hashed** — `enforce_device` needs the raw value for TOFU binding comparison; it stays plaintext in query (spec acknowledged lower sensitivity).
- **Not deployed** (dispatch rules): hub static app ships via edge caddy converge; HA `www/*.js` copies deploy via the usual `sync-ssot-from-live.sh`/`deploy-card.sh` flow. Backend mechanics verified live; post-deploy journal check = connect via hub/HA and confirm no `api_key=` in new `ada-ha-*` lines.

## Sibling-card overlap

SEC-3013 (`ada-voice-ws-api-key-leaks-into-uvicorn-2248c0`) covers the same leak from the ada-voice backend side and failed zero-commit earlier tonight (sweep returned it to backlog). This card's client-side fix is complementary, not conflicting: it reduces key material reaching the log; SEC-3013's redaction/header-auth would cover the residual fallback paths. Flagged on the card comms to avoid double work.

## spec_coverage

```yaml
spec_coverage:
  - item: "Goal: member api keys must not sit in journal logs — option (a) prefer HttpOnly session cookie for ws auth"
    status: done
    note: "All chaba-side ws clients mint ada_session and drop api_key on same-origin lanes; verified 101 + clean journal line live"
  - item: "Verify: connect a /ws session, journalctl --user -u ada-ha-tony shows no api_key value"
    status: done
    note: "Verified live via ssh idc03: cookie-only handshake accepted, journal shows device_id only"
  - item: "Do not break device-bound key auth (enforce_device still needs device_id)"
    status: done
    note: "device_id kept in query everywhere; session mint + ws send the same device_id so TOFU binding is consistent"
  - item: "consider hashing device_id in logs too"
    status: not-done
    note: "Impossible client-side: enforce_device compares the raw device_id for binding; hashing would break auth. Needs backend change if wanted — noted for SEC-3013"
  - item: "Residual: ada-webchat-card (ada-voice repo) + backend log redaction"
    status: not-done
    note: "Owned by sibling card SEC-3013 (repo: ada-voice); flagged in card comms"
```

## lessons

- curl to a ws endpoint needs `--http1.1` — HTTP/2 negotiates fine but has no Upgrade mechanism, yielding a misleading `404` from FastAPI instead of `101`.
- `tailscale serve` path mounts STRIP the prefix before proxying (`/apps/ha/ada-tony/ws` arrives at uvicorn as `/ws`) — uvicorn access logs show the stripped path.
- `/ada-ws/<inst>/` same-origin lanes only exist on the public `*.surf-thailand.com` edges (CF Access gated), not on `*.tailnet.ts.net` hostnames — test those paths on the right hostname.
- ws auth TOFU-binds on ANY authenticated request carrying device_id — session POSTs must send the same device_id the ws will use, or bound keys 401 at mint.
- Cookie `Path` from POST /api/auth/session becomes the cookie Path verbatim — pass the lane's pathname prefix (e.g. `/ada-ws/tony`), not `/`, when multiple lanes share an origin.
