# Plesk bootstrap runbook (draft)

**Status:** Draft. Verify paths/users on host before running. Prefer Ansible when SSH becomes available.

## SSOT-discovered context
- Wiki: `https://wiki.h3.gizmo-thailand.com` (MW 1.46.2, boards Plesk host).
- Host/IP (historical): `103.99.11.249`, Plesk panel `https://103.99.11.249:8443`.
- SSH `:22` historically filtered from agent hosts; FTP/Plesk file edits used historically.
- Inferred docroot: `/var/www/vhosts/ultimate-official.com/www/wiki.h3.gizmo-thailand.com/`
- Inferred LocalSettings: `<docroot>/LocalSettings.php`

## Option A - SSH (if access available)
```bash
# On operator machine with SSH access
cd /home/tony/tony-projects/infra/ansible/mediawiki
# fill inventory.ini + group_vars/mediawiki.yml (vault secrets)
ansible-playbook -i inventory.ini playbooks/hardening.yml --check --diff
ansible-playbook -i inventory.ini playbooks/hardening.yml
```

## Option B - Plesk File Manager / FTP (manual bootstrap)

1. **Backup** `LocalSettings.php` on server:
   - copy to `LocalSettings.php.bak.2026-11-27-spam-hardening`

2. **Upload** `ansible/mediawiki/files/LocalSettings.h3-hardening.php` to the wiki docroot (same directory as `LocalSettings.php`).

3. **Edit** `LocalSettings.php` and append near the end (before final custom overrides if any):
   ```php
   # BEGIN ANSIBLE H3 MEDIAWIKI HARDENING
   require_once __DIR__ . '/LocalSettings.h3-hardening.php';
   # END ANSIBLE H3 MEDIAWIKI HARDENING
   ```

4. **Lint on host** (Plesk SSH terminal if available, or PHP CLI):
   ```bash
   php -l /var/www/vhosts/ultimate-official.com/www/wiki.h3.gizmo-thailand.com/LocalSettings.php
   php -l /var/www/vhosts/ultimate-official.com/www/wiki.h3.gizmo-thailand.com/LocalSettings.h3-hardening.php
   ```

5. **Verify**
   - Open wiki in browser, check `Special:Version` loads.
   - Confirm anon cannot edit/create and account creation is disabled (per confirmed decision).
   - Confirm board-api/Ada writes still work.
   - Check RecentChanges/AbuseFilter logs after applying rules.

6. **Rollback** if broken:
   - restore `LocalSettings.php` backup
   - remove `LocalSettings.h3-hardening.php`

## After bootstrap
- Paste `files/wiki-spam-TitleBlacklist-draft.txt` into `MediaWiki:Titleblacklist`.
- Add `MediaWiki:Titleblacklist-custom-spam` message.
- Create AbuseFilter rules from `files/wiki-spam-AbuseFilter-rules.txt` as tag-only, then escalate.
- Verify Cloudflare real-IP handling before enabling IP/range blocks.

---

## Addendum: SEC-1035 private-SSO boundary (DRAFT — operator/Tony gates)

Card `mediawiki-private-sso-boundary` (SEC-1035). **This addendum is prep only.**
Tony authorized implementation on 2026-11-30 (G0) and chose the single canonical
private hostname **`wiki-internal.surf-thailand.com`** (G1), reusing Cloudflare
Access app `189b0d42-1b10-4ef8-a336-c23e0ad0306c` (chaba-team Google policy,
Tony's two emails, 720h session, `auto_redirect_to_identity=true`). No wiki,
Plesk, Cloudflare, DNS, HA-dashboard or secret operation was performed by the
agent. SSH 22/2222 is blocked — use Plesk HTTPS `:8443` (FTP 21 fallback only).

### A. Backups first (mandatory before any vhost or LocalSettings edit)

```bash
# On the Plesk host via Plesk Terminal / File Manager; adjust paths to the
# actual private-host vhost and wiki docroot discovered in the panel.
cp <wiki-docroot>/LocalSettings.php \
   <wiki-docroot>/LocalSettings.php.bak.2026-11-30-sec1035
cp /etc/nginx/conf.d/<private-host>.conf \
   /etc/nginx/conf.d/<private-host>.conf.bak.2026-11-30-sec1035
# Also export the Plesk domain/vhost config from the panel before editing.
```

Record the backup paths in the card/job SSOT before proceeding. If a backup
cannot be made, stop.

### B. Origin hardening — close the confirmed direct-origin bypass (G2)

Verified bypass: `curl -k --resolve wiki-internal.surf-thailand.com:443:103.99.11.249
https://wiki-internal.surf-thailand.com/api.php?...` returned MediaWiki 200 with
no Cloudflare Access challenge. The private surface must answer **only** through
Cloudflare.

1. On the private-host vhost (Plesk :8443), restrict the source to Cloudflare
   origin IPs only. Draft nginx-shape rules (translate to the Plesk-managed
   vhost; do not paste into a Plesk-generated file that gets regenerated):

   ```nginx
   # DRAFT - adapt to the actual Plesk vhost include mechanism
   geo $sec1035_not_cf_origin {
       default       1;
       173.245.48.0/20 0; 103.21.244.0/22 0; 103.22.200.0/22 0;
       103.31.4.0/22 0; 141.101.64.0/18 0; 108.162.192.0/18 0;
       190.93.240.0/20 0; 188.114.96.0/20 0; 197.234.240.0/22 0;
       198.41.128.0/17 0; 162.158.0.0/15 0; 104.16.0.0/13 0;
       104.24.0.0/14 0; 172.64.0.0/13 0; 131.0.72.0/22 0;
       2400:cb00::/32 0; 2606:4700::/32 0; 2803:f800::/32 0;
       2405:b500::/32 0; 2405:8100::/32 0; 2a06:98c0::/29 0;
       2c0f:f248::/32 0;
   }
   # Reject forged identity headers presented by any non-Cloudflare client.
   # MediaWiki itself never reads Cf-Access-* (see the OIDC include).
   map $http_cf_access_authenticated_user_email $sec1035_forged_header {
       default 0;
       "~."    1;
   }
   server {
       # ... private host server block ...
       if ($sec1035_not_cf_origin) { return 403; }
       if ($sec1035_forged_header) { return 403; }
   }
   ```

2. Keep the host-aware `$wgServer` on the wiki side: the private hostname must
   serve the same Wiki **without** a 301 to `wiki.h3.gizmo-thailand.com`.
   `LocalSettings.h3-oidc-private.php` sets `$wgServer` to the requested
   allowlisted host and never canonicalizes the private host to a public one.
3. Validate and reload the vhost via the panel, then re-run the V6 `--resolve`
   probe. Expected: 403 / connection refused, **not** MediaWiki 200.

### C. Schema and syntax checks (G5, before exposing the tab)

```bash
cd <wiki-docroot>
php maintenance/run.php update   # MW 1.46; creates the openid_connect table
                                 # (prior login-loop root cause was its absence)
php -l <wiki-docroot>/LocalSettings.php
php -l <wiki-docroot>/LocalSettings.h3-oidc-private.php
```

If `php -l` fails on either file, restore the LocalSettings.php backup and stop.
After the update, confirm `Special:Version` and the wiki API health endpoint.

### D. Apply the OIDC include (G5/G6)

1. Upload `ansible/mediawiki/files/LocalSettings.h3-oidc-private.php` to the
   wiki docroot (FTP/Plesk File Manager; no direct MediaWiki write).
2. Append to `LocalSettings.php`, near the end:

   ```php
   # BEGIN SEC-1035 PRIVATE SSO
   require_once __DIR__ . '/LocalSettings.h3-oidc-private.php';
   # END SEC-1035 PRIVATE SSO
   ```

3. Tony drops the dedicated Google client credentials **only** into the
   mode-0600 secret file the include expects:
   `/var/www/vhosts/system/wiki.h3.gizmo-thailand.com/etc/wiki-internal-oidc.php`
   (array keys `providerURL`, `clientID`, `clientSecret`). No secret value in
   chat, git, LocalSettings.php plaintext, or HA iframe URLs.
4. The include fails closed when the file is missing, unreadable, not mode
   0600, or missing credentials — public News stays alive either way.
   Auto-login stays off; Cloudflare Access `auto_redirect=true` handles the
   browser redirect. Do not set `$wgPluggableAuth_EnableAutoLogin=true`.

### E. Namespace decision placeholders (G3 — do NOT create yet)

`Home:`, `Ops:` and `Draft:` are **not registered** on this wiki (siteinfo shows
only Infrastructure 3000, PrivateNews 3002, Education 3004, Reports 3006).
Before adding any Lockdown rule, Tony must decide for each of the three:

| Namespace | Decision placeholder | Lockdown read rule (only after decision) |
| --- | --- | --- |
| `Home:` | `[ ] alias of an existing namespace` / `[ ] new namespace (id TBD)` | inhouse/sysop; no `*` grant |
| `Ops:` | `[ ] alias of an existing namespace` / `[ ] new namespace (id TBD)` | inhouse/sysop; no `*` grant |
| `Draft:` | `[ ] alias of an existing namespace` / `[ ] new namespace (id TBD)` | inhouse/sysop/members; no `*` grant |

Do not re-apply Cargo declare/store — `python3 scripts/wiki-cargo-check.py`
gate is exit 0 (233 rows).

### F. Verify (read-only script + one human login)

Run `ansible/mediawiki/scripts/verify-private-sso.sh` for V1/V2/V5/V6 probes;
V3/V4/V7 need a real browser login (Google blocks iframe sign-in). Expected
end state: public News anon 200, private namespace deny/302, Tony→inhouse allow,
Ada sysop retained, spoofed header deny, direct-origin deny, extensions listed.

### G. Rollback

1. Restore the HA Private Wiki tab from its prior snapshot (approval for push).
2. Remove the hostname from Cloudflare Access app `189b0d42…` / delete added DNS.
3. Comment out the OIDC include lines, restore `LocalSettings.php` from the
   timestamped backup, `php -l`, re-check `Special:Version`.
4. Revert the vhost from its timestamped backup; re-run V1/V2 to confirm anon
   News 200 and `Infrastructure:` `accessdenied`. Public News and Lockdown are
   never modified by this change.
