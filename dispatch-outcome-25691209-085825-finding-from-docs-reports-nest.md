# Dispatch outcome — nesttools-door-google-gdrive (SEC-1913)

## What was done

Recorded a dated verdict for each of the four Google write rows from the
SEC-1901 write-door audit (`docs/reports/nesttools-write-door-audit-2026-12-06.md`).
DONE WHEN satisfied — every row now carries a verdict in
`docs/ssot/infrastructure/ssot.tools.yml` `notes:`.

**Key finding — the audit's premise was half wrong.** "Google OAuth
refresh tokens live on the ada backend hosts; writes go straight to
Google APIs" holds only for calendar/tasks. The drive/docs rows
terminate at the **doc-archive service** (idc03 tailnet `:11025`,
`X-API-Key`), which holds the Drive OAuth itself:

- `docs.drive` → **door-enforced** (corrected). search/show/get/update
  all map to doc-archive endpoints; `update` = `PUT /v1/drive/file/{id}`
  (in-place replace, google-native refused, 25 MB cap).
- `docs.archive` → **door-enforced** (corrected). `action=archive` →
  `POST /v1/archive`; the MDDB `documents` bank is `writable:false`, so
  doc-archive is the only write path.
- `cal.write` / `cal.tasks` → **lane-only → accepted-risk-with-reason**.
  `backend/google_calendar.py` calls Google direct with per-identity
  OAuth on ada backends; scopes are narrow (`calendar.readonly` +
  `calendar.events` + `tasks`, no drive), gates are real (confirmed +
  server-minted `cfm-*` token + `ADA_READ_ONLY` + secondary block +
  per-lane `write:` routing — kk writes land on her own account). A
  door adds credential centralization but no tier enforcement until the
  signed actor envelope (`nesttools-lane-identity-contract`) — same
  reasoning as the 2026-12-08 HA-actuation verdict.

## Evidence

- Live from tony-dell 2026-12-09: `GET :11025/health` →
  `{"ok":true,"drive":"reachable"}`; unauthenticated `POST /v1/archive`,
  `GET`/`PUT /v1/drive/file/{id}` all → 401.
- Fingerprint: the 2026-10-10 session-audit error `drive get failed:
  HTTP 404 {"detail":...}` exists only in `stacks/idc01/doc-archive/
  doc_archive.py` (FastAPI `detail` format) — proof the voice `drive`
  tool calls the service, not Google APIs.
- `stacks/idc01/doc-archive/README.md` §"Drive browse/edit": "Ada's
  `drive_*` tools call these"; ada backends carry `DOC_ARCHIVE_URL` +
  `DOC_ARCHIVE_API_KEY` (line_relay.image-delivery.patch, job docs).
- Calendar side: `docs/ssot/apps/ssot.apps.ada-calendar.yml` — token
  files, scopes, CALENDAR_WRITE_TOOLS gate, per-lane providers.

## Files changed (commit d6c72f29333 on dispatch branch, not pushed)

- `docs/ssot/infrastructure/ssot.tools.yml` — dated SEC-1913 verdicts on
  cal.write, cal.tasks, docs.archive, docs.drive.
- `docs/reports/nesttools-write-door-audit-2026-12-06.md` — post-audit
  addendum correcting the two rows + recording cal.* reasoning.
- `docs/ssot/jobs/security/2026-12-09-nesttools-google-gdrive-verdicts.yml`
  — trail doc.

## How to verify

```
python3 -c "import yaml; d=yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml')); rows={t['name']:t for t in d['tools']}; print([n for n in ('cal.write','cal.tasks','docs.drive','docs.archive') if 'SEC-1913' not in str(rows[n].get('notes',''))])"
# → []

curl -s http://idc03.taila0626a.ts.net:11025/health   # → {"ok":true,"drive":"reachable"}
curl -s -o /dev/null -w '%{http_code}' -X PUT http://idc03.taila0626a.ts.net:11025/v1/drive/file/x -d '{"content":"x"}'  # → 401
```

`node scripts/ssot-validate-all.mjs` — my files valid; the 2 reported
errors are pre-existing in unrelated job files (same as noted by the
earlier provider-gates dispatch).

## Notes / decision flagged

- No follow-on card filed: the systemic tier gap is already carded
  (`nesttools-lane-identity-contract`); flip conditions for cal.* are
  recorded in the verdict notes (scope widening, sensitivity growth,
  member-lane write expansion).
- Optional hardening noted, not carded: `PUT /v1/drive/file/{id}` can
  update any file the whole-drive token sees — deliberately broad per
  the service README.

lessons:
- Write-door audits must trace the tool's HTTP client, not just the registry backend string — a FastAPI `{"detail":...}` error string in a session-audit report fingerprinted doc-archive as the real write path for docs.drive.
- doc-archive (stacks/idc01/doc-archive → idc03:11025) is the Drive door: sole holder of Drive OAuth, X-API-Key + tailnet, exposes archive + drive browse/edit — credential custody already matches the unified-door goal for the gdrive leg.
- Per-identity OAuth (per-lane token files, kk→her own Google account) changes the risk math vs a shared service account — weigh WHO the token can impersonate, not just where it lives.
- ssot-validate-all.mjs takes >60s on this repo; the 2 standing YAML errors (jobs/ada + jobs/home-assistant 2026-12-09 files) are pre-existing noise, not yours.
