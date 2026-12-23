# doc-archive (idc03)

Document archiving API per `docs/kb/document-archive-service.md`: page images
in (base64, RAM-only) → sha256 + dhash → dedup against MDDB → resumable
upload to `gdrive:ada-nest/ada-documents/<YYYY>/<slug>/` → one metadata doc in the
MDDB `documents` collection. No page bytes ever hit idc03's disk or MDDB.

Transport is direct Drive REST (resumable PUT + `alt=media` GET) with the
OAuth refresh_token taken from the `[gdrive]` section of `rclone.conf` —
see `drive_client.py` (factored from `scripts/gdrive-archive.py`).

## Layout

| file | purpose |
|---|---|
| `drive_client.py` | Drive REST client: token refresh, find/mkdir, resumable upload, `alt=media` download, retry+backoff on 401/403/429/5xx |
| `doc_archive.py` | FastAPI app + MDDB client (stdlib urllib) + sha256/dhash dedup |
| `doc-archive.service` | systemd **user** unit (venv + uvicorn) |
| `doc-archive.container` | rootless-podman quadlet alternative (host net) |
| `Dockerfile` | image for the quadlet (`localhost/doc-archive`) |
| `deploy.sh` | **superseded** by `ansible/playbooks/deploy-doc-archive.yml` — kept for reference only |
| `doc-archive.env.example` | env template → `~/.config/secrets/doc-archive.env` |
| `tests/` | pytest suite; Drive + MDDB fully mocked |

## Endpoints

All require `X-API-Key` except `GET /health*`.

- `POST /v1/archive` — `{slug, doc_type, files:[{name, data_b64}]}`
  - exact sha256 hit in MDDB → returns existing `{archive_id, folder_id,
    page_ids, dedup:"exact"}` with no re-upload
  - dhash hamming ≤ 6 (`DHASH_MAX_HAMMING`) → archives anyway, response
    carries `dedup:"near"` + `dedup_candidates[]`
  - otherwise `dedup:"none"`; always returns
    `{archive_id, folder_id, manifest_id, page_ids[], dedup, dedup_candidates[]}`
  - 409 if `ada-documents/<YYYY>/<slug>/` already exists
- `GET /v1/archive/{slug}` → `{archive_id, mddb, manifest}`
- `GET /v1/archive/{slug}/page/{n}` → streams page bytes (`n` is 1-based),
  `X-Page-Sha256` header carries the manifest hash
- `GET /health` → `{ok:true, drive:"reachable"|"unreachable"}` (unauthenticated)

### Drive browse/edit (2026-09-30)

Whole-Drive access beyond the archive tree — Ada's `drive_*` tools call
these:

- `GET /v1/drive/search?q=&mime=&limit=` — name/fullText search, optional
  mimeType filter (`image/`, `video/`, `application/pdf`)
- `GET /v1/drive/file/{id}` — metadata + inline text for text/google-docs
  (exported), or `media_url` for binaries
- `PUT /v1/drive/file/{id}` `{content, mime}` — in-place content replace
  for regular files (google-native docs → 400 with guidance)
- `POST /v1/drive/media-token` `{file_id}` → `{url, ttl_s}` — mints a
  15-min fetch URL (`DRIVE_MEDIA_TTL_S`) that vcast displays can load
  with no api key
- `GET /v1/drive/media/{id}?t=<token>` — streams file bytes; the `?t=`
  token is the auth (file-bound)

### Gmail door (2026-12-15)

`/v1/gmail/*` federates the `ada-gmail-token.json` OAuth grant (scopes
`gmail.readonly` + `gmail.modify` + `gmail.send`, minted by
`scripts/ada/gmail-auth.py`) to agents through this same X-API-Key door —
agents never hold the token. `gmail_client.py` is stdlib-only like
`drive_client.py`.

- `GET /v1/gmail/profile` — account profile (`emailAddress`, `messagesTotal`)
- `GET /v1/gmail/labels` — label list
- `GET /v1/gmail/messages?q=&unread=&label=&limit=` — Gmail-search
  summaries `[{id,threadId,date,from,to,subject,snippet,labels}]`;
  `limit` capped at `GMAIL_LIST_MAX` (each hit costs an extra metadata
  fetch — the per-user quota is tight)
- `GET /v1/gmail/messages/{id}?full=true` — one message; `full=true`
  adds decoded text body capped at `GMAIL_TEXT_MAX_BYTES`
- `POST /v1/gmail/send` `{to, subject, body, cc?, bcc?}` — plain-text
  send as the ada-gmail account. Write op: lanes must gate behind
  confirmed + owner-tier; the door itself only checks the shared key
  (accepted-risk until the lane identity contract lands)

Returns 503 when `GMAIL_TOKEN_FILE` is absent.

### Google Photos Picker (2026-09-30)

Since 2025-03 Google limits the Photos Library API to app-created media —
the picker is the only way to reach library photos:

- `POST /v1/photos/picker` → `{session_id, picker_uri, expire_time}`;
  the user opens `picker_uri` on a signed-in device and selects items
- `GET /v1/photos/picker/{session_id}` → `{picked, items[{id, type,
  baseUrl, mimeType, filename}]}` once `mediaItemsSet`; baseUrls work
  directly for ~60 min (`=w2048` resizes images, `=dv` streams video)

Requires `GPHOTO_REFRESH_TOKEN` in doc-archive.env — a
`photospicker.mediaitems.readonly` grant minted by `gphoto-auth.py`
(run on any machine with a browser; it prints the env line). Without it
the picker endpoints return 501 while Drive keeps working.

Example:

```bash
curl -s http://100.102.134.91:11025/v1/archive \
  -H "X-API-Key: $KEY" -H 'Content-Type: application/json' \
  -d '{"slug":"a-68-sale","doc_type":"condo-sale","files":[
        {"name":"p1.jpg","data_b64":"'"$(base64 -w0 p1.jpg)"'"}]}'
```

## Env (`~/.config/secrets/doc-archive.env`, 0600)

| var | default | notes |
|---|---|---|
| `DOC_ARCHIVE_API_KEY` | — | required; or `DOC_ARCHIVE_API_KEYS=k1,k2` |
| `DOC_ARCHIVE_BIND` | — | `100.102.134.91` (idc03 tailnet IP) |
| `DOC_ARCHIVE_PORT` | — | `11025` |
| `RCLONE_CONF` | `~/.config/rclone/rclone.conf` | needs `[gdrive]` client_id/secret/token |
| `MDDB_BASE` | `http://100.102.134.91:11023` | |
| `MDDB_COLLECTION` | `documents` | |
| `DRIVE_ROOT` | `ada-documents` | root folder **name** (name-keyed lookup, not a path); lives at `ada-nest/ada-documents` since 2026-11 |
| `DHASH_MAX_HAMMING` | `6` | near-dup threshold |
| `DOC_ARCHIVE_MAX_FILES` | `50` | per request |
| `GMAIL_TOKEN_FILE` | `~/.config/secrets/ada-gmail-token.json` | OAuth JSON; `/v1/gmail/*` → 503 when absent |
| `GMAIL_LIST_MAX` | `50` | cap on `/v1/gmail/messages` `limit=` |
| `GMAIL_TEXT_MAX_BYTES` | `65536` | cap on decoded body in `?full=true` |

## Deploy

Canonical actuator: `ansible/playbooks/deploy-doc-archive.yml` (registered
in `scripts/ops/converge-check.py` — daily `--check` drift detection,
apply-gated restart):

```bash
ansible-playbook ansible/playbooks/deploy-doc-archive.yml --limit idc03 --check --diff
ansible-playbook ansible/playbooks/deploy-doc-archive.yml --limit idc03 -e doc_archive_apply=true
```

`deploy.sh` below is superseded (manual scp+ssh; it once left
`gmail_client.py` undeployed for 3 days — DEV-0109/OPS-0113). Kept for
reference; do not run for routine deploys.

Manual fallback only:

1. Copy `[gdrive]` rclone.conf creds to idc03 (design doc §4, option a).
2. `install -m600 doc-archive.env.example ~/.config/secrets/doc-archive.env`
   on idc03, edit in a real `DOC_ARCHIVE_API_KEY`.
3. `./deploy.sh` — copies source to `~/.local/share/doc-archive`, builds
   `venv`, installs/enables `doc-archive.service`, curls `/health`.
   Quadlet instead: scp `doc-archive.container` + `Dockerfile`, `podman
   build -t localhost/doc-archive`, `systemctl --user start doc-archive`.

## Tests

```bash
python3 -m venv --system-site-packages /tmp/doc-archive-venv  # or any venv
/tmp/doc-archive-venv/bin/pip install fastapi pillow pytest httpx
cd stacks/idc01/doc-archive
/tmp/doc-archive-venv/bin/python -m pytest tests/ -q
```

Covers: happy path (upload + MDDB doc + GET endpoints), exact-dup
short-circuit, near-dup candidates, auth failures, bad base64, Drive retry
on 500.
