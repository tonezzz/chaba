# Dispatch outcome — remainder of ada-ws-apikey-query-log-hygiene (spec-gap)

Date: 2026-12-22 · Branch: `dispatch/20261222-214125-remainder-of-ada-ws-apikey-que` · Card: `ada-ws-apikey-query-log-hygiene-spec-gap` (OPS-3075)

## What this dispatch found and did

Both uncovered spec items live in the **ada-voice repo**, not chaba — and this dispatch's worktree/rules are chaba-scoped (merge-sweep merges `dispatch/*` branches per `card.action.repo`, so ada-voice commits made here would strand). Rather than strand work, I verified the real state live and re-carded both items onto correctly-scoped `repo: ada-voice` cards with full specs.

### Verified live state (idc03, this session)

- **Backend log redaction is merged but NOT deployed.** SEC-3013 landed `backend/log_redact.py` + header/subprotocol-ready auth on ada-voice `origin/main` (`01c543a9`, merged 21:08). idc03's prod checkout is still at `e8f75a1`; `ada-ha-tony.service` has been active since 20:47 — pre-redaction code.
- **The leak is still live:** `journalctl --user -u ada-ha-tony` shows **58 plaintext `api_key=ada-...` hits today**, latest `21:21 device_id=termux-spike [accepted]`. My earlier curl probe 404'd (path/routing), but real client traffic proves the point.
- **`ada-webchat-card.js` still sends `?api_key=`** — deliberately kept by SEC-3013 (cross-origin boards-WP widget: no cookie possible, browsers can't set WS headers). Server-side scrub is its only protection until subprotocol auth exists.
- **`device_id` hashing exists nowhere** — `log_redact.py` explicitly keeps `device_id` visible. Feasible server-side (filter touches log records only; `enforce_device` still reads raw `ws.query_params`), and worth doing: device_id is the second factor for device-bound keys.
- Sibling SEC-3013 spec-gap already finished: `devin-spike-20261222` rotated on idc03 at 21:33 (old key 401s, new key 200s).

### Cards filed (the actual deliverable)

- **OPS-3080 `ada-voice-deploy-log-redact-idc03-20261222`** (repo: ada-voice, dispatch, high) — run `deploy-ada.sh` on idc03, verify `api_key=<redacted>` in journal. Deploy-only; stops the live leak.
- **SEC-3081 `ada-voice-ws-log-hygiene-hardening-20261222`** (repo: ada-voice, dispatch) — (1) hash `device_id` in `log_redact` output as `dev-<sha256[:12]>`, (2) ws subprotocol auth (`Sec-WebSocket-Protocol: ada-key.<key>`) + migrate `ada-webchat-card.js` off `?api_key=`, (3) deploy + journal verify.

Trail doc: `docs/ssot/jobs/ada/2026-12-22-ws-apikey-log-hygiene-spec-gap.yml`.

## spec_coverage

```yaml
spec_coverage:
  - item: "consider hashing device_id in logs too"
    status: not-done
    note: "Designed + carded as SEC-3081 item 1 (dev-<sha256[:12]> in log_redact output, auth path untouched). Implementation is ada-voice repo work — outside this chaba worktree's merge lane."
  - item: "Residual: ada-webchat-card (ada-voice repo) + backend log redaction"
    status: partial
    note: "Backend log redaction code merged to ada-voice origin/main (01c543a9) but NOT deployed — verified live: idc03 checkout e8f75a1, service up since 20:47, 58 plaintext api_key hits today. ada-webchat-card still on ?api_key= by design. Deploy -> OPS-3080; webchat subprotocol auth -> SEC-3081."
```

## lessons

- A spec-gap card inherits the parent's repo — when the uncovered items live in a different repo, re-card them on the right repo rather than committing cross-repo work that merge-sweep can't land (it merges per `card.action.repo` only).
- "Merged" != "deployed" for ada-voice: idc03 is a deploy-only checkout; check `ActiveEnterTimestamp` + `git log -1` + a live journal probe before claiming a logging fix is live.
- `journalctl --user -u ada-ha-*` is the consumer-proof surface for log-hygiene cards — 58 plaintext hits today proved the deploy gap better than any config check.
- ws subprotocol (`Sec-WebSocket-Protocol: ada-key.<key>`) is the only URL-free credential channel for cross-origin browser widgets — cookies die on SameSite/Lax, WS headers are unsettable from JS.
