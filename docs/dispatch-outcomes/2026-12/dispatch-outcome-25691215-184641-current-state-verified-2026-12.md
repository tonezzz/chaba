# Dispatch outcome — nesttools-gmail-gdrive-door-for-non-ada-bb4c2c

Card: federate Gmail + Google Drive access for non-Ada lanes (devin,
ada-ocb/opencode) through the NestTools registry, reusing the
doc-archive door on idc03 tailnet :11025. Card spec recommended option
(b): extend doc-archive with `/v1/gmail/*`.

## What changed

**Door (doc-archive service, `stacks/idc01/doc-archive/`)**
- NEW `gmail_client.py` — stdlib Gmail API client (profile,
  list_labels, list_messages, get_message, send; RFC822 raw →
  base64url), same style as `drive_client.py`.
- `doc_archive.py` — `GET /v1/gmail/profile`, `GET /v1/gmail/labels`,
  `GET /v1/gmail/messages` (param `max`→`limit`, fixes a
  `TypeError: 'int' object is not callable` shadowing bug),
  `GET /v1/gmail/messages/{id}?full=`, `POST /v1/gmail/send`. Auth
  inherited from app-level `Depends(require_api_key)`; `/health`
  stays open. Env: `GMAIL_TOKEN_FILE`, `GMAIL_LIST_MAX=50`,
  `GMAIL_TEXT_MAX_BYTES=65536`; 503 when token file missing, 502 on
  grant rejection.
- `doc-archive.env.example` + `README.md` updated; 15 pytest tests
  green (`/tmp/doc-archive-venv/bin/python -m pytest tests/ -q`).

**Devin lane (MCP)**
- NEW `mcp-servers/doc-archive-mcp/server.py` — FastMCP stdio proxy,
  9 tools: `drive_search/get/media_token/update`,
  `gmail_profile/labels/search/read/send`.
- NEW `ansible/files/mcp-scripts/allowlist.doc-archive.json` (full
  9) + `allowlist.doc-archive-readonly.json` (7 reads); env carries
  `${DOC_ARCHIVE_API_KEY}` expanded by `mcp-allowlist.py` from
  `~/.config/secrets/*.env`.
- `deploy-mcp-scripts.yml` — both allowlists added to tony-dell,
  tony-omen, tony-macbook matrices.
- `scripts/devin/devin-dispatch.sh` — SHADOW maps `doc-archive` →
  readonly allowlist so unattended dispatch sessions get reads only.

**ada-ocb lane (staged drop)**
- `integrations/ada-voice/opencode/ada_mcp.py` — Drop 27: `_doc_archive`
  helper (env `ADA_DOC_ARCHIVE_URL` default
  `http://100.102.134.91:11025`, key from `ADA_DOC_ARCHIVE_API_KEY`
  or `DOC_ARCHIVE_API_KEY` in `~/.config/secrets/*.env`) + 9 bridge
  tools `ada_drive_*`/`ada_gmail_*`; two-call `confirmed=true` gate
  on `ada_drive_update` + `ada_gmail_send` mirroring `ada_card_action`.
  File now exports 39 tools; syntax-checked.
- `integrations/ada-voice/README.md` — Drop 27 entry with
  prerequisites + install steps.

**Registry / SSOT**
- `ssot.tools.yml` — provider row `mcp.doc_archive` (agents: devin,
  `status: staged`) + 9 tool rows (`drive.*`, `gmail.*`; reads
  `policy: read, secondary: true`; mutations `policy: confirmed,
  secondary: false`; all `status: staged` pending live surfaces).
- `ssot.mcp.yml` — `doc-archive` server entry, `status: blocked`
  (declared ahead of activation) with the 5-step activation
  checklist; generated mcpServers emits it `disabled: true` (same
  pattern as `google-home`).
- `ssot.mcp-tools.yml` — `google_drive` + `gmail` policy domains +
  `doc-archive` server registry row (`status: blocked`).
- `ssot.mcp-wrappers.yml` — `allowlist-doc-archive` +
  `allowlist-doc-archive-readonly` rows; also backfilled
  `allowlist-mcp-health`/`allowlist-icloud`/`allowlist-ha-michael`
  rows verbatim from master — the worktree base predated them and
  their absence caused a `--check` FAIL.
- `ssot.secrets.yml` — new `doc-archive-door` api-key entry (slots
  tony-dell/tony-omen/tony-macbook/idc02, all pending provisioning)
  + `ada-gmail-token` consumers/notes updated (doc-archive.service
  consumer, 2026-12-15 re-consent, Testing-consent 7-day expiry
  warning).
- Job trail: `docs/ssot/jobs/mcp-tools/2026-12-15-nesttools-gmail-gdrive-door.yml`.
- Regenerated artifacts committed: `ada-ocb/ada-control.tools.json`
  (all 9 tools, correct read/confirmed policies),
  `devin/mcpServers.tony_omen.json`, `mcp-wrappers.expected`.

## Result

`python3 scripts/gen-tool-surfaces.py --check` → **0 failures**.
Remaining warnings are all expected: 9× `ada_mcp.py declared_not_live`
(staged Drop 27 vs live idc03 checkout — clears when ada-voice merges)
+ 4 pre-existing manifest `declared_not_live` (asset_save, kk_places,
wp_read, wp_update — same on master).

## How to verify

- `cd stacks/idc01/doc-archive && pytest tests/ -q` → 15 passed.
- `python3 scripts/gen-tool-surfaces.py --check` → 0 failures.
- After follow-through: `curl -H 'X-API-Key: …' http://100.102.134.91:11025/v1/gmail/profile`.

## Not done (needs deploy/merge — out of dispatch scope)

1. idc03 doc-archive redeploy (`deploy.sh`) + `GMAIL_TOKEN_FILE` in
   `doc-archive.env`.
2. Provision `~/.config/secrets/doc-archive-door.env` on tony-dell,
   tony-omen, idc02.
3. `deploy-mcp-scripts.yml` run + `generate-mcp-config.py` + flip
   `ssot.mcp.yml doc-archive` to operational + registry `staged`→active.
4. ada-voice merge of Drop 27 + deploy.
5. Publish Gmail OAuth consent screen (`gmail-oauth-publish-consent-screen`)
   — refresh token still on 7-day Testing expiry.

lessons:
- gen-tool-surfaces.py --check FAIL "mcp-wrappers missing active binding" can be worktree-base drift, not your edit — diff ssot.mcp-wrappers.yml against master before chasing it (this base predated the allowlist-mcp-health/icloud/ha-michael rows).
- FastAPI `max` is a builtin — naming a query param `max` shadows it and `max(1, min(...))` raises TypeError; use `limit`.
- ssot.mcp.yml `status: blocked` servers still emit generated mcpServers entries with `disabled: true` — declare-ahead-of-activation is a supported pattern (google-home precedent).
- mcp-allowlist.py expands `${VAR}` in allowfile env from `~/.config/secrets/*.env` (last file wins) — door keys never enter git or the deployed JSON.
- ada_mcp.py bridge tools belong in the staged integrations/ada-voice drop, not live — registry rows must stay `status: staged` or --check fails on declared_not_live.
