# dispatch-outcome — mediawiki-private-sso-boundary (SEC-1035)

## What changed

The MediaWiki "one-Wiki/two-surfaces" boundary was implemented live on the
ReadyIDC/Plesk host via the FTP webroot path (`~/.config/secrets/wiki-h3-gizmo.env`
`WIKI_FTP_*`), which prior sessions believed did not exist. Three additive
blocks were deployed to `LocalSettings.php` (timestamped backup
`LocalSettings.php.bak.20261130194228` left on the host):

1. **CF-edge origin guard** — for `Host: wiki-internal.*`, requests whose
   `REMOTE_ADDR` is not a Cloudflare IP get a bare 403 before MediaWiki runs.
   This closes the direct-to-origin bypass of Cloudflare Access that earlier
   sessions flagged as the top blocker.
2. **Email→inhouse hook** — `$wgHooks['PluggableAuthUserAuthorization']`
   closure maps `tonezzz@hotmail.com` / `tonezzzz@gmail.com` to the `inhouse`
   group via `UserGroupManager::addUserToGroup` (add-only, fires for new and
   existing OIDC users). Needed because PluggableAuth 7.5 `mapped` groupsync
   cannot consume scalar claims.
3. **Home/Ops/Draft namespaces** — NS 3008–3013 (+talks) registered with
   Lockdown read+edit = `inhouse,sysop`, matching Infrastructure posture.
   These namespaces did not exist before (design-doc blocker B2 resolved).

Probe files were deleted from the webroot. `LocalSettings.php` contains DB
credentials and `$wgSecretKey` — it was never committed to the repo.

## Result / verification (all live-tested 2026-11-30)

- `api.php siteinfo`: Home/Ops/Draft registered (3008–3013).
- Anon reads: `Infrastructure:Hosts`, `Home:`/`Ops:`/`Draft:` test pages,
  `Education` → `accessdenied`; `News/Countries/Thailand` → READ-OK.
  (New-namespace deny proven by creating pages as Ada, checking anon
  accessdenied, then deleting them.)
- `curl --resolve wiki-internal.surf-thailand.com:443:103.99.11.249` →
  **403 Forbidden** (origin bypass closed; previously served MW 200).
- Via Cloudflare: `wiki-internal.surf-thailand.com` → 302 to
  `chaba-team.cloudflareaccess.com` login (Access policy intact).
- Public OIDC: "Sign in with Google" POST on `Special:UserLogin` →
  `accounts.google.com` OAuth URL with `redirect_uri=wiki.h3...` — flow
  intact after the change.
- Spoofed `Cf-Access-Authenticated-User-Email` header → still `accessdenied`.
- Ada HA dashboard Private Wiki tab already points at
  `wiki-internal.surf-thailand.com` (pre-existing; no creds in iframe URL).

## How to verify / finish

- One human Google sign-in on `wiki-internal.surf-thailand.com` (through
  Cloudflare Access) completes the last unproven hop: the auth hook should
  add Tony's user to `inhouse` — check `Special:ListUsers` afterwards.
- Job trail: `docs/ssot/jobs/infrastructure/2026-11-30-mediawiki-private-sso-boundary.yml`
  (full blocker list + rollback steps).
- Rollback: re-upload `LocalSettings.php.bak.20261130194228` as
  `LocalSettings.php` via FTP.

## Remaining blockers (documented in job file)

- OIDC end-to-end unverified — needs one human Google login.
- `action=userrights` API returns `badtoken` for Ada despite valid CSRF
  (edit/delete work in the same session; she holds the `userrights` right).
  Non-blocking: Ada is already `sysop` and Lockdown allows `sysop`.
- board-api `WIKI_USER=ada` login → HTTP 403 (bot password likely stale);
  affects board-api `/wiki/*` endpoints, unrelated to this change.
- `wiki-internal.h3.gizmo-thailand.com` alias now fully denied (no CF path)
  — intentional; canonical private name is the surf-thailand one.

lessons:
- FTP webroot access (WIKI_FTP_* in ~/.config/secrets/wiki-h3-gizmo.env) works on the ReadyIDC Plesk wiki host — "no ops path" was outdated; no PHP CLI though, so verify PHP by behavior not lint.
- MediaWiki api.php `userrights` can return badtoken while edit/delete accept the same CSRF token — check module availability/permissions before assuming session breakage.
- PluggableAuth OIDC initiation is the UserLogin form POST (`pluggableauthlogin0` button), not a POST to Special:PluggableAuthLogin — the latter is the OAuth callback URL and returns pluggableauth-fatal-error without state.
- Direct-to-origin bypass of Cloudflare Access is closable at the app layer: gate on REMOTE_ADDR∈CF-ranges for the private Host header — header spoofing cannot forge the TCP peer.
- Lockdown deny on a nonexistent page is invisible (returns 'missing', not 'accessdenied') — verify namespace rules by creating a real page first.
