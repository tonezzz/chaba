# Ansible / MediaWiki hardening (H3 wiki)

Ready-to-commit **draft** for hands-off MediaWiki spam hardening and cleanup workflows.

## Scope

Targets `wiki.h3.gizmo-thailand.com` (MediaWiki 1.46.2, Plesk host, behind Cloudflare), based on the 2026-11-23 spam audit.

**Confirmed decisions (2026-11-23):**
- Disable anonymous editing and account creation.
- AbuseFilter rollout: yes (tag/log first, then escalate).
- Cloudflare edge controls: yes (with allowlists for legitimate board-api/service paths).
- Post-change verification: yes.

## Layout

```text
ansible/mediawiki/
  ansible.cfg
  inventory.example.ini
  .gitignore
  group_vars/
    mediawiki.example.yml
  playbooks/
    hardening.yml
    spam_cleanup.yml
  roles/
    mediawiki_hardening/
    mediawiki_spam_cleanup/
  files/
    LocalSettings.h3-hardening.php          # managed include (deploy target)
    wiki-spam-LocalSettings-draft.php       # reference draft
    wiki-spam-AbuseFilter-rules.txt         # paste/import into Special:AbuseFilter
    wiki-spam-TitleBlacklist-draft.txt      # paste into MediaWiki:Titleblacklist
    wiki-spam-cleanup-manifest.json         # vetted cleanup manifest
  docs/
    board-api-wiki-spam-cleanup-spec.md
```

## Quick start

1. **Inventory & vars**
   ```bash
   cd ansible/mediawiki
   cp inventory.example.ini inventory.ini
   cp group_vars/mediawiki.example.yml group_vars/mediawiki.yml
   # edit values, then encrypt secrets:
   ansible-vault encrypt group_vars/mediawiki.yml
   ```
   **SSOT-discovered (verify):** boards Plesk host `103.99.11.249` (`boards.h3.gizmo-thailand.com` / `wiki.h3.gizmo-thailand.com` in `/etc/hosts`), docroot clue `/var/www/vhosts/ultimate-official.com/www/wiki.h3.gizmo-thailand.com/`. Prior SSOT cards reported SSH `:22` filtered/blocked from agent hosts; Plesk panel was historically at `https://103.99.11.249:8443`. If SSH is blocked, use Plesk file manager/API, FTP (historical method), or a host/jump with access.

2. **Hardening deploy (dry-run first)**
   ```bash
   ansible-playbook -i inventory.ini playbooks/hardening.yml --check --diff
   ansible-playbook -i inventory.ini playbooks/hardening.yml
   ```

3. **Spam cleanup (dry-run default)**
   ```bash
   ansible-playbook -i inventory.ini playbooks/spam_cleanup.yml -e mw_cleanup_dry_run=true
   ```
   Real deletion is intentionally blocked in this draft until board-api `wiki.spam_cleanup` or a vetted MW API CSRF+delete flow with Vault credentials and audit logging is implemented.

## What Ansible should manage

| Area | Use Ansible | Notes |
|---|---|---|
| LocalSettings hardening | Yes | Deploy managed `LocalSettings.h3-hardening.php`; bootstrap include once. Do not regex-edit monolithic LocalSettings. |
| PHP lint / backup / rollback | Yes | Role backs up LocalSettings and lints PHP before finishing. |
| MediaWiki update.php | Optional | Enable task when extension/config changes require it. |
| AbuseFilter / TitleBlacklist | Partial | Rules are provided as files; applying via MW API/admin UI needs careful auth. Prefer board-api allowlisted endpoint. |
| Spam deletion | Partial | Preferred: board-api narrow cleanup endpoint. Direct MW API possible only with Vault creds + CSRF flow + audit. |
| Cloudflare WAF/rate limits | Yes | Use scoped CF API token in Vault; idempotent rules; allowlist board-api/service paths. |
| StopForumSpam cron/denylist | Yes | Add timer/cron + report-only first; requires real-IP handling. |

## Safety guardrails

- **No secrets in git**: `.gitignore` excludes real inventory/group_vars; use Ansible Vault.
- **Idempotent deploys**: managed include file + `blockinfile` marker.
- **Dry-run by default** for cleanup.
- **Backups + lint**: LocalSettings backup and `php -l` checks in hardening role.
- **Scoped privilege**: prefer board-api narrow endpoint over raw MW admin creds.
- **Post-deploy verification**: real CF client IP visible; anon edit/create blocked; board-api/Ada writes still work; AbuseFilter/TitleBlacklist behave as expected.

## One-time bootstrap note

The hardening role appends this include to `LocalSettings.php` (if missing):

```php
require_once __DIR__ . '/LocalSettings.h3-hardening.php';
```

Review Plesk host paths, PHP user/group, and existing extension loads before first apply.
