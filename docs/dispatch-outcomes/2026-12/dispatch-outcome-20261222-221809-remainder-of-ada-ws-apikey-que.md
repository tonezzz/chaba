# Dispatch outcome — remainder of ada-ws-apikey-query-log-hygiene-spec-gap (spec-gap level 2)

Date: 2026-12-22 · Branch: `dispatch/20261222-221809-remainder-of-ada-ws-apikey-que` · Card: `ada-ws-apikey-query-log-hygiene-spec-gap-spec-gap`

## What this dispatch found and did

Both uncovered items are ada-voice repo work — undeliverable from this chaba worktree (merge-sweep merges `dispatch/*` per `card.action.repo`). Instead of re-declaring and re-carding a third time, I verified the live state on idc03 and found the situation had moved: **the backend log redaction is now deployed and verified working**, and the two follow-up cards the previous dispatch filed had a routing bug leaving them dark.

### Verified live (idc03, this session ~22:24 +07)

- **Deploy already happened — not via OPS-3080.** `~/CascadeProjects/ada-voice` ff-merged to `a12ce31` at 22:01:16 (the speaker-identity deploy; `01c543a9` log_redact is an ancestor). `ada-ha-tony` restarted 22:06:07 on the new code. `backend/log_redact.py` present; `pwa_server.py:54-61` installs `SecretScrubFilter` at module load.
- **Consumer proof:** ws probe `…/apps/ha/ada-tony/ws?device_id=dispatch-verify-redact&api_key=ada-FAKEredactcheck20261222&…` → journal shows `"WebSocket /ws?device_id=dispatch-verify-redact&api_key=<redacted>&channel=web&mode=text" 403`. Secret scrubbed; `device_id` plaintext as designed. Zero plaintext `api_key=ada-` hits in `journalctl --user -u ada-ha-tony` since the 22:06 restart.
- **device_id hashing: not implemented anywhere.** Live journal line above shows raw `device_id`. Owned by SEC-3081 item 1.
- **ada-webchat-card.js still sends `?api_key=`** (pwa/cards/, ~line 180) — cross-origin widget, no cookie/header path for browsers; subprotocol auth is SEC-3081 item 2. Server-side scrub covers it meanwhile.
- Correct probe path is `https://idc03.taila0626a.ts.net/apps/ha/ada-tony/ws` (tailscale-serve :443 mount) — `:10000` is board-api only and 404s.

### Board actions (the actual deliverable)

- **Root cause found:** OPS-3080 and SEC-3081 were filed via `POST /card` *without* `from:devin` → `actor()` defaulted to `tony` → `_auto_arm_followup` (devin-only, OPS-2688) refused the arm → both sat in backlog with no `action.status`, invisible to kanban-dispatch.
- **SEC-3081 queued** via `/action do=queue` → `status=queued, executor=devin` — kanban-dispatch will claim it. It carries the only remaining work: device_id hashing + webchat subprotocol auth + deploy/verify.
- **OPS-3080 closed** via `/action do=close` with live-verify evidence — its goal (deploy + journal verify) is satisfied; queueing it would have re-run `deploy-ada.sh` (drains live ws sessions) for zero gain.

Trail doc: `docs/ssot/jobs/ada/2026-12-22-ws-apikey-log-hygiene-spec-gap-r2.yml`.

## spec_coverage

```yaml
spec_coverage:
  - item: "consider hashing device_id in logs too"
    status: not-done
    note: "Verified live 22:24: journal shows raw device_id=dispatch-verify-redact — hashing exists nowhere. Implementation carded as SEC-3081 item 1 (dev-<sha256[:12]> in log_redact output, auth path untouched) and now QUEUED for dispatch."
  - item: "Residual: ada-webchat-card (ada-voice repo) + backend log redaction"
    status: partial
    note: "Backend log redaction DONE+verified live: deployed a12ce31@22:01, api_key=<redacted> in journal probe 22:24, zero plaintext hits since restart. ada-webchat-card still sends ?api_key= (no browser alternative) — subprotocol auth is SEC-3081 item 2, now queued; server-side scrub covers it until then."
```

Note for the next spec-gap dispatch: the level-3 remainder card will fire on the not-done/partial above — its job is to verify SEC-3081's merge+deploy live state (device_id=dev-<hash>, webchat on subprotocol) and close the chain. Do not re-implement; SEC-3081 owns the code.

## lessons

- Dispatch-filed follow-up cards must pass `"from":"devin"` on POST /card — `actor()` defaults to `tony` and `_auto_arm_followup` only arms devin-filed specced backlog cards; a tony-filed card sits dark forever (this stranded OPS-3080/SEC-3081 for ~30min).
- ada-voice deploys ride ANY origin/main ff-merge on idc03 — a card's deploy goal can be satisfied by an unrelated deploy; check checkout HEAD + `ActiveEnterTimestamp` + a live journal probe before queueing a deploy card (OPS-3080 was closed verified without burning a dispatch).
- Log-redaction consumer proof needs no real key: probe with a FAKE `api_key=` — uvicorn logs the request line even on 403, so `<redacted>` vs plaintext is directly observable.
- Correct ada-ha-tony probe URL is `https://idc03.taila0626a.ts.net/apps/ha/ada-tony/ws` — port 10000 is board-api only; the :443 tailscale-serve mount strips `/apps/ha/ada-tony` before uvicorn sees `/ws`.
