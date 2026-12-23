# Dispatch outcome — ada-phone-websocket-error

**Card:** ada-phone-websocket-error (ADA-2880) · **Dispatch:** 25691220-213038-tony-reported-verbatim-at-2026 · **Host:** tony-dell → idc03

## What happened

Tony reported "Web socket error" on chaba-phone at 21:23 +07 right after the
`user-tony-phone` invite redeemed. Diagnosis on idc03 (`journalctl --user -u
ada-ha-tony`) showed the phone's ws handshakes never reached the `/ws`
handler: `pwa/app.js` `appBasePath()` returned `"/"` at the root mount, so
every URL became `//ws` / `//api/...`. The `//api` fetches parse as
protocol-relative (host `api`) and die client-side with zero server trace;
the `//ws` WebSocket reached uvicorn as path `//ws`, matched no route, fell
into the catch-all `/` StaticFiles mount and died on
`assert scope["type"] == "http"` — six ASGI AssertionError clusters
(21:21:45–21:22:41) matching the phone's app-launch/reconnect cycles.

Key state verified: `user-tony-phone` status=issued, person=Tony,
ha_person=person.tony, device-bound (TOFU, len=32) — auth/device was NOT
the failure; it was a client-side URL bug, not proxy transport, mic
permissions, or provider failure.

## Fix (deployed)

ada-voice commit `f7bc3bbc` on `main`, deployed to idc03 via
`~/.local/bin/deploy-ada.sh` ~21:44 +07 (merge → tool-lint clean → pytest
2122 passed → 45s drain → all 7 ada units active):

- `pwa/app.js` `appBasePath()`: `|| "/"` → `|| ""` (root base is empty, same
  convention as ada-chat-card.js / ada-keys-card.js / cms/index.html)
- `pwa/app.js` `systemLabel()`: `return path || "/"` (display unchanged)
- `pwa/guest/guest.js` `basePath()`: same latent bug fixed
- `pwa/index.html` `app.js?v=12`→`?v=13`; `pwa/guest/index.html`
  `guest.js`→`?v=1` (cache-bust; no service worker exists)

## Verification

- Served: `GET /` + `GET /app.js?v=13` on :8002 and via
  `https://idc03.taila0626a.ts.net` show the fixed `appBasePath()`.
- Consumer proof (~21:45 +07, phone 100.92.65.6): `GET /api/auth/status`
  200 → `POST /api/auth/session` 200 → `WebSocket /ws` **[accepted]** →
  `session=… client connected (caller=user-tony-phone)` → `Gemini Live
  session connected` → live voice conversation followed.
- Tony confirmed via Ada: "Verified fixed: user confirmed websocket working
  on chaba-phone now" (card comms via answers.jsonl 14:44 UTC).

## Deliverables

- Fix: `tonezzz/ada-voice@f7bc3bbc` (deployed, verified)
- Job record: `docs/ssot/jobs/ada/2026-12-20-ada-phone-websocket-error.yml`
- Follow-up card filed: `ada-ws-apikey-query-log-hygiene` (SEC-2888) —
  `/ws` api_key appears in uvicorn access logs (pre-existing for all
  sessions; seen during verification).

## Residuals (not blockers)

- `//ws`-style stray websocket upgrades still hit the StaticFiles assert —
  harmless ASGI exception noise, only stale/cached clients produce it.
- `invite/index.html finish()` hardcodes `location.href="/"` — fine now
  that root works; mount-relative redirect would be tidier.

spec_coverage:
  - item: "1. Inspect ada-ha-tony logs 21:22-21:26 +07 for ws auth denials, sessions, disconnects, provider failures, client IPs — determine whether phone handshake reached service"
    status: done
    note: "journalctl pulled; phone cycles + 6 StaticFiles AssertionErrors identified; handshake reached uvicorn as //ws but never the /ws route"
  - item: "2. Verify user-tony-phone key state approved/issued; compare bound device id vs presented — hashes/prefixes only"
    status: done
    note: "status=issued, device bound len=32 sha256/8=18002bec; ws later presented matching device_id (caller=user-tony-phone)"
  - item: "3. Distinguish auth/device mismatch vs proxy transport vs mic/permission vs provider failure"
    status: done
    note: "root cause = client URL bug (appBasePath '/'), not auth/proxy/mic/provider; provider connect verified post-fix"
  - item: "4. Small repo fix via normal ada-voice dispatch/deploy path, or phone/browser corrective action / user steps"
    status: done
    note: "ada-voice f7bc3bbc pushed + deploy-ada.sh on idc03; live ws accepted caller=user-tony-phone; Tony confirmed"
  - item: "5. Coordinate with parent session through card comms; no secrets"
    status: done
    note: "progress + root-cause + verification comms posted; all tokens/keys redacted; follow-up card SEC-2888 filed"

lessons:
  - "'//path' in fetch() is protocol-relative (host becomes 'api'), not a path — fails client-side with zero server trace; only the absolute-URL WebSocket variant reaches the backend."
  - "Websocket upgrades that miss their route fall into StaticFiles mounts and die on assert scope[\"type\"]==\"http\" — check for ASGI AssertionError clusters when a ws 'never arrived'."
  - "ada-voice PWA base-path convention: root mount base is \"\" never \"/\" — app.js/guest.js were the outliers vs ada-chat-card/keys-card/cms."
  - "Every /ws connect logs ?api_key= in the uvicorn access line — member keys land in journalctl (filed SEC-2888)."
