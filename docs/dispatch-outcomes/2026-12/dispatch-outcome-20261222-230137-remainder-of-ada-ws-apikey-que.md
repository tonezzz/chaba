# Dispatch outcome — remainder of ada-ws-apikey-query-log-hygiene-spec-gap-spec-gap (spec-gap level 3)

Date: 2026-12-22 · Branch: `dispatch/20261222-230137-remainder-of-ada-ws-apikey-que` · Card: `ada-ws-apikey-query-log-hygiene-spec-gap-spec-gap-spec-gap`

## What this dispatch found and did

This was meant to be the verify-and-close dispatch: check whether SEC-3081's merge+deploy made the last two spec items live. Verified live on idc03 — **the code merged but the deploy never ran, and no card owned it.** I filed the missing deploy card (OPS-3085, queued) rather than self-deploying (dispatch rails bar deploy unless the task says so; prod restart of 7 ada units belongs to a deploy card — OPS-3080 precedent).

### Verified live (idc03, this session ~23:05 +07)

- **SEC-3081 merged to ada-voice `origin/main` at 23:00** — `8275bb8` (device_id hashing in `log_redact.py` → `dev-<sha256[:12]>`, auth path untouched) + `ada-key.*` WS subprotocol auth in `backend/auth.py` (precedence header→subprotocol→query→cookie) + `pwa/cards/ada-webchat-card.js` keyless-URL subprotocol offer with one-shot `?api_key=` fallback. Confirmed in-tree via `git show origin/main:` on all three files; merge commit `972ecdc2`.
- **NOT deployed:** idc03 `~/CascadeProjects/ada-voice` still at `a12ce31` (behind origin/main by 3); `ada-ha-tony` active since 22:06:07 — pre-SEC-3081 code.
- **Live journal proof of the remaining gap:** `WebSocket /ws?device_id=chaba-phone&api_key=<redacted>` [accepted] at 22:50 — api_key scrub live since OPS-3080's 22:06 deploy, but `device_id` sits **raw**. Hashing exists only in the undeployed tree.
- **Deploy was orphaned:** SEC-3081 sits in `review` with `action.status=done` but carries **no `deploy:` block** → `deploy-preflight.py` skips it (`no-deploy-block`). Its outcome doc explicitly declared deploy "Not run — it is explicitly after merge". No other open card covered the deploy.

### Board action (the actual deliverable)

- **OPS-3085 `ada-voice-deploy-sec3081-idc03-20261222`** filed via `POST /card` `from=devin` → auto-armed `queued` (OPS-2688). repo: ada-voice, dispatch/devin, priority medium. Spec carries verified context, exact `deploy-ada.sh` steps, producer verify (units + `/api/health`), consumer verify (fake-key ws probe must log `api_key=<redacted>` AND `device_id=dev-<12hex>`, never raw), webchat residual note, rollback.

Trail doc: `docs/ssot/jobs/ada/2026-12-22-ws-apikey-log-hygiene-spec-gap-r3.yml`.

## spec_coverage

```yaml
spec_coverage:
  - item: "consider hashing device_id in logs too"
    status: partial
    note: "Implemented+merged+tree-verified (8275bb8: device_id=<v> -> dev-<sha256[:12]> in log render only, enforce_device untouched) but NOT live — idc03 runs a12ce31, journal shows raw device_id=chaba-phone @22:50. Deploy queued as OPS-3085; next remainder dispatch should be verify-only."
  - item: "Residual: ada-webchat-card (ada-voice repo) + backend log redaction"
    status: partial
    note: "Backend log redaction DONE+live since 22:06 (api_key=<redacted> in journal, re-verified this session). ada-webchat-card subprotocol auth merged (ada-key.* offer, keyless URL, query fallback) but NOT deployed — same OPS-3085 deploy carries it; server-side scrub covers the interim."
```

Note for the next spec-gap dispatch (level 4): its job is verify-only — check OPS-3085's outcome, then `journalctl --user -u ada-ha-tony` on idc03 for `device_id=dev-` and a webchat `channel=web` connect with no `api_key=` in URL. Do not re-implement; SEC-3081 owns the code, OPS-3085 owns the deploy.

## lessons

- A dispatch card whose spec ends "deploy after merge" can strand the deploy when it runs on a non-target host — SEC-3081 merged cleanly yet never deployed. After any ada-voice merge, check the prod checkout HEAD + `ActiveEnterTimestamp` before declaring the chain closed.
- Cards in `review`/`done` with `action.status=done` but no top-level `deploy:` block are invisible to `deploy-preflight.py` (`no-deploy-block`) — merged ada-voice work needing prod requires either the `deploy: {target: ada-voice-prod}` block or a dedicated deploy dispatch card (OPS-3080/OPS-3085 pattern).
- `POST /card` with `from=devin` + `column:backlog` + non-empty `spec` auto-arms to `queued` on create (OPS-2688) — response `status:"queued"` confirms; no separate `/action do=queue` needed.
