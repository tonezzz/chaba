# Dispatch outcome — wiki-secret-rotation-post-exposure (assessment)

Card: `wiki-secret-rotation-post-exposure` (SEC-1778) · 2026-12-05

## What was done

Verified the three claims in the card spec against live state and wrote the
rotation runbook. **No secrets were rotated** — Tony's board decision
(2026-12-05 09:25, `wait-for-panel`) already stands: bundle all rotations
when SYS-1748 Plesk credentials land.

## Findings (all verified live)

1. **wgSecretKey rotation via FTP — feasible NOW.** `wiki-ftp.py list`
   returned the 59-entry webroot; `fetch LocalSettings.php` OK (175-line
   skeleton, `$wgSecretKey` at L107, `$wgDBpassword` L63, `$wgUpgradeKey`
   L114). Push path has controller-local backup + optional byte-verify.
   Only gate is approval — deferred per Tony's answer.

2. **DB password — confirmed blocked on SYS-1748.** Card
   `readyidc-plesk-ops-path-ssh` is `awaiting_action`; no SSH, FTP jail
   can't reach MySQL/Plesk. Rotation strictly waits for panel/SSH.

3. **OIDC client secret — VERIFIED NOT EXPOSED.**
   `etc/wiki-internal-oidc.php` is inside the webroot (FTP jail = docroot)
   but executes as PHP: `GET /etc/wiki-internal-oidc.php` → HTTP 200,
   **0 bytes**. Grep of all 20 fetched backups on idc02: **zero** `GOCSPX-*`
   literals and zero literal `clientsecret` assignments — the Google secret
   was always external-file based, never inline in LocalSettings.php.
   `.htaccess` denies `*.bak*` in all subdirs (403 verified). OIDC
   rotation is optional hygiene, not incident-driven.

## Deliverable

- `docs/ssot/jobs/security/2026-12-05-wiki-secret-rotation-assessment.yml`
  — full assessment + step-by-step rotation runbook for when panel access
  lands (single fetch→edit→push covering wgDBpassword + wgSecretKey +
  wgUpgradeKey), plus the optional wgSecretKey-only early path and the
  optional OIDC console rotation.

## How to verify

- Job file above contains the evidence list (probe results, grep counts).
- Re-run probes: `curl -sI https://wiki.h3.gizmo-thailand.com/etc/wiki-internal-oidc.php`
  → 200/0B; `.bak` variants → 403; `api.php` → 200.
- Card comms has the summary entry from this session.

## Notes

- `$wgAuthenticationTokenVersion` bump flagged as optional-with-caution:
  it invalidates bot passwords/OAuth tokens (would break
  `wiki-talk-watch.py`'s `WIKI_PASSWORD` login until re-authed).
- Residual: `etc/` inside the public docroot is safe only because the file
  is `.php`-executed — documented in the job file.

lessons:
- FTP jail = docroot: `etc/wiki-internal-oidc.php` is web-reachable but PHP-executed (0-byte 200) — "not source-exposed" is verified by probing the URL, not by assuming the path is outside webroot.
- `grep -l GOCSPX` on the fetched backup set settles "was secret X exposed" definitively — proved the OIDC secret was never in the downloadable files.
- The rotate-vs-wait decision was already answered on the card (wait-for-panel) — check card `requests:` before re-asking; this dispatch's value was verification + runbook, not a new decision.
