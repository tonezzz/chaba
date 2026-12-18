# Dispatch outcome — doc-archive deploy.sh gmail_client.py fix

Card: `doc-archive-deploy-sh-missing-gmail-clie-e2be6a` (ref DEV-0109)
Branch: `dispatch/25691218-160720-update-stacks-idc01-doc-archiv`
Commit: `1511febed8b` — `fix(doc-archive): ship gmail_client.py in deploy.sh scp + Dockerfile`

## What changed

- `stacks/idc01/doc-archive/deploy.sh`
  - scp list now ships all 5 app files: `drive_client.py`, `doc_archive.py`,
    `gmail_client.py`, `mirror-to-ha-www.sh`, `requirements.txt`
    (previously 4 — `gmail_client.py` was missing, so the next deploy would
    have left `doc_archive.py`'s `from gmail_client import Gmail` (line 34)
    to ImportError-crash the service).
  - Added a post-deploy probe: `GET /v1/gmail/profile` must not return 404
    (404 = stale `doc_archive.py` without the gmail routes → deploy fails).
    401 = auth-enforced (expected without X-API-Key), 503 = gmail token file
    absent (documented valid state per README) — both pass and are echoed.
- `stacks/idc01/doc-archive/Dockerfile`
  - `COPY drive_client.py doc_archive.py gmail_client.py ./` — the quadlet
    path (`podman build` → `localhost/doc-archive` image referenced by
    `doc-archive.container`) had the same gap: the image would crash on
    startup without `gmail_client.py`. `doc-archive.container` itself is a
    quadlet unit with no file list — only the Dockerfile needed the fix.

## Audit notes

- Tests: `tests/test_doc_archive.py` already imports `gmail_client`
  (line 22) and all gmail-client tests exist — no test/verification file
  list needed updating. Tests run from the repo checkout, not the deployed
  dir.
- `gphoto-auth.py` intentionally NOT shipped — it's a manual OAuth consent
  helper meant to run on a browser-equipped machine, not imported by
  `doc_archive.py`.
- **Latent finding (not fixed, flagged on card):** the quadlet mounts only
  `rclone.conf` into the container. `GMAIL_TOKEN_FILE` defaults to
  `~/.config/secrets/ada-gmail-token.json` → in-container
  `/root/.config/secrets/ada-gmail-token.json`, which is NOT volume-mounted.
  If the quadlet path is ever used, gmail endpoints will 503 unless the
  token file is added as a `Volume=` line (careful: podman auto-creates a
  missing bind source as a directory — only add it where the file exists,
  or document the prerequisite).

## Verification

- `bash -n stacks/idc01/doc-archive/deploy.sh` — clean.
- Extracted the remote `ssh "$HOST" "set -e ..."` block, simulated the
  local double-quote unescaping, `bash -n` on the result — clean.
- `pytest stacks/idc01/doc-archive/tests/` — 15 passed.
- Confirmed FastAPI app-level `dependencies=[Depends(require_api_key)]`
  does NOT run for unmatched paths (verified with TestClient: existing
  route without key → 401, unknown path → 404), so the 404-vs-401 probe
  actually distinguishes stale vs current code.
- scp line confirmed to include all 5 files.

## How to verify after merge

- `git show` the commit; `bash -n stacks/idc01/doc-archive/deploy.sh`.
- Next real `deploy.sh` run will ship `gmail_client.py` and print
  `gmail route check: HTTP 401` on idc03.

lessons:
- doc_archive.py does `from gmail_client import Gmail` at module top — any deploy path (scp list, Dockerfile COPY, image build) that ships doc_archive.py must ship gmail_client.py too; check ALL deploy surfaces, not just the one named in the card.
- deploy.sh's remote block is a double-quoted ssh string — verify inner-script syntax by simulating `\"`/`\$`/`\<newline>` unescaping before `bash -n` on the extracted block.
- FastAPI app-level `dependencies=` do not run on unmatched paths — a no-key probe returns 401 for existing routes but 404 for missing ones, making status-code probes a valid stale-deploy detector.
- Quadlet audit ≠ file list: doc-archive.container has no COPY/Volume for app code (image does), but its Volume= mounts decide whether new env-referenced secret files (e.g. ada-gmail-token.json) actually reach the container.
