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
# on tony-dell or idc02 (env file exists on both)
python3 scripts/wiki/wiki-ftp.py list                      # NLST webroot
python3 scripts/wiki/wiki-ftp.py fetch LocalSettings.php -o /tmp/ls.php
python3 scripts/wiki/wiki-ftp.py push /tmp/ls.php LocalSettings.php
python3 scripts/wiki/wiki-ftp.py delete stale.bak --yes    # DELE, irreversible
python3 scripts/wiki/wiki-ftp.py stat LocalSettings.php
```

**FTPS is the default** (explicit `AUTH TLS` on :21 — ProFTPD supports it,
verified 2026-12-05; implicit :990 is filtered). Credentials no longer
cross the wire plaintext. `--no-tls` is the escape hatch only.

`push` **backs up by default to the CONTROLLER**, not the webroot: the
existing remote is downloaded to
`~/.local/state/chaba/wiki-webroot/backups/<remote>.bak.YYYYMMDD-HHMMSS`
(mode 600) before STOR. **Never create remote `.bak` siblings** — the
webroot is publicly served and extensionless `.bak` files leaked
`LocalSettings.php` source (DB creds + `$wgSecretKey`) until cleaned up
2026-12-05; `--remote-backup` exists only for non-secret files.
`--no-backup` exists but is not recommended; `--dry-run` previews.
Rollback = `push` the newest local backup back. `delete` has NO backup —
it requires `--yes` (and `--dry-run` previews).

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
| `converge`| render every file in `wiki_managed_files`, push each only on drift | `wiki_apply=true` + `card_id` (localhost-scoped play — no --limit) |
| `push`    | upload `wiki_local_file` (default: fetched copy)    | same gate |
| `delete`  | DELE `wiki_remote_file` — irreversible, no backup | same gate + script `--yes`; post-delete `stat` must return rc=4 |

`converge` manages **two** webroot files (play 2 loops
`tasks/wiki-webroot-converge.yml` per entry of `wiki_managed_files`):

- `LocalSettings.h3-hardening.php` ← `templates/LocalSettings.h3-hardening.php.j2`
  (ALL custom MediaWiki config — see below)
- `.htaccess` ← `templates/dot-htaccess.j2` — Apache `FilesMatch` deny for
  backup/dotfile/dump patterns; verified 403 on `*.bak.*` probes
  (2026-12-05). Defense-in-depth behind the controller-local backup rule.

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
then (converge) `api.php` is probed for consumer proof; `delete` is
verified by `stat` returning rc=4. Rollback = push the newest local
`backups/` snapshot back.

## Conventions (learned 2026-11-06 → 2026-11-30)

- **Backup first, always — controller-side.** Pre-upload snapshot lands in
  `~/.local/state/chaba/wiki-webroot/backups/` (mode 600/700), never in
  the webroot: anything in the docroot is publicly fetchable and
  non-`.php` names serve as plain text. (2026-12-05 incident: 20
  `LocalSettings.php.bak.*`/`.devin-backup-*` files were publicly
  downloadable — fetched to idc02 `backups-20261205/`, then deleted.)
- **`LocalSettings.php` is never committed** — DB creds + `$wgSecretKey`.
- **Verify PHP by HTTP behavior, not lint** — no `php -l` on the host.
- **ALL custom config lives in the include.** `LocalSettings.php` is a
  ~175-line skeleton: install boilerplate + secrets (DB creds,
  `$wgSecretKey`, `$wgUpgradeKey`, cache paths) + host detection + the
  `require_once __DIR__ . '/LocalSettings.h3-hardening.php';`. Everything
  else — PluggableAuth/OpenIDConnect + OIDC secret-file load, all
  extension loads, every namespace + Lockdown permission block,
  inhouse/members groups, CSP frame-ancestors, the SEC-1035 edge
  guard/auth-hook/Home-Ops-Draft — is in the include, template-managed
  by `wiki_action=converge`
  (`ansible/playbooks/templates/LocalSettings.h3-hardening.php.j2`).
  Hand-edits to the include are drift and get reverted on converge;
  skeleton edits should be rare (secret rotation = fetch→edit→push).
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
- 2026-12-05: FTPS default-on (AUTH TLS), `delete` subcommand + gated
  playbook action, SEC-1035 blocks migrated into managed include;
  `wiki-h3-gizmo.env` provisioned on idc02 for ada-ocb sessions.
- 2026-12-05 (later): **public secret exposure found + fixed** — remote
  `.bak.*` files were downloadable; 20 backups pulled local + deleted,
  push backups now controller-local only (SEC-1778 tracks rotation).
  Then ALL custom config migrated into the include — `LocalSettings.php`
  is now a 175-line secrets+boilerplate skeleton. `.htaccess` deny rules
  added as a second converge-managed file; converge is now multi-file.
