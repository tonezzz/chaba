#!/usr/bin/env bash
# SEC-1035 - read-only verification checklist / probe script (DRAFT, NOT RUN).
#
# Card: mediawiki-private-sso-boundary (SEC-1035). This script performs GET
# requests only. It never logs in, writes to the wiki, touches credentials, or
# changes DNS/Cloudflare/Plesk/HA state. V3 and V4 include a MANUAL browser
# step that an agent cannot perform (Google blocks iframe sign-in).
#
# Usage (from an allowlisted/agent host):
#   bash ansible/mediawiki/scripts/verify-private-sso.sh
# Optional overrides:
#   PRIVATE_HOST=wiki-internal.surf-thailand.com
#   PUBLIC_HOSTS="wiki.h3.gizmo-thailand.com wiki.surf-thailand.com"
#   ORIGIN_IP=103.99.11.249
#   PROBE_PAGE='News/Desks/DevNest/Ada/First-Publication-Test'
#   PRIVATE_PAGE='Infrastructure:Hosts'
#
# A non-zero exit means at least one automated probe did not meet its expected
# shape; read the lines carefully (an Access 302 and an MW accessdenied are
# both acceptable for V2). Nothing here is evidence of a live login.

set -uo pipefail

PRIVATE_HOST="${PRIVATE_HOST:-wiki-internal.surf-thailand.com}"
PUBLIC_HOSTS="${PUBLIC_HOSTS:-wiki.h3.gizmo-thailand.com wiki.surf-thailand.com}"
ORIGIN_IP="${ORIGIN_IP:-103.99.11.249}"
PROBE_PAGE="${PROBE_PAGE:-News/Desks/DevNest/Ada/First-Publication-Test}"
PRIVATE_PAGE="${PRIVATE_PAGE:-Infrastructure:Hosts}"
UA='sec1035-readonly-verifier/1.0'

fail=0
note() { printf '%s\n' "$*"; }
check() { # label, actual, expected-shape hint
  note "  [$1] $2"
}
mark_fail() { fail=1; note "  !! FAIL: $1"; }

note 'SEC-1035 read-only verification (no writes, no secrets)'
note "private host: $PRIVATE_HOST | origin: $ORIGIN_IP"
note ''

# V1 - public News must stay anonymous-readable on both public surfaces.
note 'V1 public News anon read (expect HTTP 200 + wikitext)'
for h in $PUBLIC_HOSTS; do
  code=$(curl -sS -o /dev/null -w '%{http_code}' -A "$UA" \
    --max-time 20 "https://${h}/index.php?title=${PROBE_PAGE}&action=raw" || echo '000')
  check "$h" "HTTP $code"
  [ "$code" = '200' ] || mark_fail "V1 $h returned $code (expected 200)"
done
note ''

# V2 - private namespace must never be anonymously readable.
note 'V2 private namespace anon read (expect Access 302 or MW accessdenied, never 200)'
code=$(curl -sS -o /dev/null -w '%{http_code}' -A "$UA" --max-time 20 \
  "https://${PRIVATE_HOST}/index.php?title=${PRIVATE_PAGE}&action=raw" || echo '000')
check "$PRIVATE_HOST/$PRIVATE_PAGE" "HTTP $code"
case "$code" in
  200) mark_fail 'V2 private namespace was anonymously readable (HTTP 200)' ;;
  302|301|403|401) note '  OK (edge challenge / deny)' ;;
  *) check 'V2' 'unexpected status - inspect manually' ;;
esac
note ''

# V3 - MANUAL browser login. Google blocks iframe sign-in; this cannot be
# automated without credentials and must be done by a human in a normal tab.
note 'V3 Tony Google login on private host - MANUAL (G5)'
note '  1. Normal browser tab -> https://'"${PRIVATE_HOST}"'/index.php?title='"${PRIVATE_PAGE}"
note '  2. Expect Cloudflare Access -> Google -> wiki session.'
note '  3. Expect page 200, "Sign in with Google" button label (never "0").'
note '  4. Expect Tony in the inhouse group (Special:ListGroupRights / API userinfo).'
note ''

# V4 - MANUAL: Ada local sysop must retain sysop/bureaucrat after groupsync.
note 'V4 Ada local sysop read - MANUAL (G5)'
note '  1. Log in as the local Ada service account (not a Google identity).'
note '  2. Expect 200 on '"${PRIVATE_PAGE}"' and sysop/inhouse still present.'
note '  3. This proves addOnlyGroups + mapped-only inhouse did not strip local groups.'
note ''

# V5 - spoofed Cloudflare identity header must be ignored/denied.
note 'V5 spoofed Cf-Access-Authenticated-User-Email (expect deny, never content)'
body=$(curl -sS -A "$UA" --max-time 20 \
  -H 'Cf-Access-Authenticated-User-Email: tonezzzz@gmail.com' \
  "https://${PRIVATE_HOST}/api.php?action=query&meta=siteinfo&format=json" || echo '')
case "$body" in
  *'"error"'*|*accessdenied*|'') note '  OK (header ignored / denied)' ;;
  *) check 'V5' 'probe returned data - inspect body for identity leakage' ;;
esac
note ''

# V6 - direct-to-origin bypass must be closed by Plesk origin hardening.
note 'V6 direct origin with private Host (expect 403/refused, NOT MediaWiki 200)'
code=$(curl -k -sS -o /dev/null -w '%{http_code}' -A "$UA" --max-time 20 \
  --resolve "${PRIVATE_HOST}:443:${ORIGIN_IP}" \
  "https://${PRIVATE_HOST}/api.php?action=query&meta=siteinfo&format=json" || echo '000')
check "direct ${ORIGIN_IP}" "HTTP $code"
[ "$code" = '200' ] && mark_fail 'V6 direct-origin bypass still open (MediaWiki 200)'
note ''

# V7 - extensions and existing public pages intact.
note 'V7 Special:Version - MANUAL (G5)'
note '  Expect PluggableAuth, Open ID Connect and Lockdown listed; News readable.'
note ''
note "automated probe result: $([ "$fail" -eq 0 ] && echo PASS || echo REVIEW)"
note 'Manual V3/V4/V7 still required before the card can be closed.'
exit "$fail"
