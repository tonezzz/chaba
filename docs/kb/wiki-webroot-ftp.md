# Wiki webroot access — FTP bridge (LocalSettings.php & friends)

How to read/write files in the MediaWiki docroot on the ReadyIDC/Plesk
host. Codified 2026-12-04 (was ad-hoc FTP since 2026-11-06).

## The path

- Host: `h3.gizmo-thailand.com` → origin `103.99.11.249` (ReadyIDC/Plesk).
  The `*.surf-thailand.com` names are Cloudflare-proxied — **FTP will not
  pass Cloudflare**; always use the h3 name / origin IP.
- No SSH ops path (port 22 filtered; alt ports probed closed 2026-11-24).
  `WIKI_SSH_*` vars exist in the env file but no listener answers.
- Plesk FTP is jailed: login lands **directly in the MediaWiki docroot**.
  No PHP CLI, no `/etc`, no `/var/www` — webroot files only.
- Credentials: `~/.config/secrets/wiki-h3-gizmo.env` →
  `WIKI_FTP_HOST` / `WIKI_FTP_USER` (`ada-ocb`) / `WIKI_FTP_PASSWORD`.
  Populated on **tony-dell** (full slot incl. `WIKI_*` bot/SSH vars) and
  **idc02** (FTP vars only — for the ada-ocb/OpenChamber session; slot
  declared 2026-12-04). Plain-FTP, passive mode.

## Tools

### `scripts/wiki/wiki-ftp.py` — generic client (stdlib ftplib)

```bash
# on tony-dell (or anywhere the env file exists)
python3 scripts/wiki/wiki-ftp.py list                      # NLST webroot
python3 scripts/wiki/wiki-ftp.py fetch LocalSettings.php -o /tmp/ls.php
python3 scripts/wiki/wiki-ftp.py push /tmp/ls.php LocalSettings.php
python3 scripts/wiki/wiki-ftp.py stat LocalSettings.php
```

`push` **backs up by default**: the remote is renamed to
`<remote>.bak.YYYYMMDD-HHMMSS` before upload (the `.devin-backup-*` /
`.bak.*` trail in the webroot is this convention). `--no-backup` exists
but is not recommended; `--dry-run` previews.

### `ansible/playbooks/wiki-webroot.yml` — governed wrapper

Runs `hosts: localhost` on whichever controller has the env file —
tony-dell or idc02 (the ada-ocb pane runs it locally:
`cd ~/CascadeProjects/chaba && scripts/ansible-run.sh
playbooks/wiki-webroot.yml -e wiki_action=...`). Actions via
`-e wiki_action=`:

| action    | what it does                                        | approval |
|-----------|-----------------------------------------------------|----------|
| `list`    | NLST the webroot                                    | none     |
| `fetch`   | download `wiki_remote_file` → `~/.local/state/chaba/wiki-webroot/` | none |
| `converge`| render `LocalSettings.h3-hardening.php.j2`, push only on drift | `wiki_apply=true` + `card_id` (localhost-scoped play — no --limit) |
| `push`    | upload `wiki_local_file` (default: fetched copy)    | same gate |

```bash
# drift check on the managed include (read-only):
scripts/ansible-run.sh playbooks/wiki-webroot.yml --check --diff \
  -e wiki_action=converge

# gated apply:
scripts/ansible-run.sh playbooks/wiki-webroot.yml \
  -e wiki_action=converge -e wiki_apply=true -e card_id=<CARD>

# ad-hoc: fetch → edit → push LocalSettings.php
scripts/ansible-run.sh playbooks/wiki-webroot.yml \
  -e wiki_action=fetch -e wiki_remote_file=LocalSettings.php
# ...edit ~/.local/state/chaba/wiki-webroot/LocalSettings.php...
scripts/ansible-run.sh playbooks/wiki-webroot.yml \
  -e wiki_action=push -e wiki_remote_file=LocalSettings.php \
  -e wiki_apply=true -e card_id=<CARD>
```

Every push is verified: the remote file is fetched back and byte-compared,
then (converge) `api.php` is probed for consumer proof. Rollback = push
the newest `.bak.*` / workdir copy back.

## Conventions (learned 2026-11-06 → 2026-11-30)

- **Backup first, always.** Timestamped `.bak.` / `.devin-backup-*` sibling
  on the host before any edit; rollback is re-uploading it.
- **`LocalSettings.php` is never committed** — DB creds + `$wgSecretKey`.
- **Verify PHP by HTTP behavior, not lint** — no `php -l` on the host.
- **Managed config lives in the include file.** `LocalSettings.php` ends
  with `require_once __DIR__ . '/LocalSettings.h3-hardening.php';` —
  Chaba-owned settings (CDN proxies, anon-edit lockdown, extension loads,
  AbuseFilter/TitleBlacklist/Captcha) belong in that file, which is
  template-managed by `wiki_action=converge`
  (`ansible/playbooks/templates/LocalSettings.h3-hardening.php.j2`).
  Hand-edits to it will be flagged as drift and reverted on next converge.
- The namespace/Lockdown/edge-guard/auth-hook blocks added 2026-11-30
  (SEC-1035) still live **inline** in `LocalSettings.php` — migrating them
  into the include is a possible follow-up, not yet done.
- `WIKI_FTP_HOST` must stay the **h3/origin name**, not a surf-thailand
  name — CF proxying breaks FTP.

## History

- 2026-11-06: Education/Reports namespaces via FTP edit (backup
  `.devin-backup-education-*`).
- 2026-11-23: `buttonLabelMessage` for PluggableAuth (OPS-0029);
  `LocalSettings.h3-hardening.php` created (spam-hardening pass).
- 2026-11-30: SEC-1035 private-SSO boundary — edge guard, auth hook,
  Home/Ops/Draft namespaces (backup `.bak.20261130194228-sec1035-pre`).
- 2026-12-04: this bridge codified — `wiki-ftp.py` + `wiki-webroot.yml`.
