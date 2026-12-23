<?php
/**
 * SEC-1035 - Private MediaWiki SSO include - REVIEW DRAFT, NOT APPLIED.
 *
 * Card: mediawiki-private-sso-boundary (SEC-1035)
 * Decision: Tony G0 authorization 2026-11-30; G1 canonical private hostname
 *           wiki-internal.surf-thailand.com, reusing Cloudflare Access app
 *           189b0d42-1b10-4ef8-a336-c23e0ad0306c (chaba-team Google policy,
 *           Tony's two emails, 720h, auto_redirect_to_identity=true).
 *
 * Bootstrap (only after G2/G3/G5/G6 are cleared and LocalSettings.php is
 * backed up):
 *   require_once __DIR__ . '/LocalSettings.h3-oidc-private.php';
 *
 * Install target: <wiki docroot>/LocalSettings.h3-oidc-private.php
 * Secret target (Tony drops it, mode 0600, never in git/chat):
 *   /var/www/vhosts/system/wiki.h3.gizmo-thailand.com/etc/wiki-internal-oidc.php
 *   returning an array with keys providerURL, clientID, clientSecret
 *   (lowercase variants accepted). The file must be mode 0600.
 *
 * Design rules enforced here:
 *  - Only the private host gets OIDC config; public hosts keep anonymous
 *    News reads and never auto-login.
 *  - Host-aware $wgServer keeps the canonical URL on the requested host:
 *    no 301 of wiki-internal.surf-thailand.com to a public hostname.
 *  - No Cf-Access-* identity header is read or trusted by MediaWiki.
 *  - Secrets are read from the 0600 file only; none are stored in this file.
 *  - Fail closed when the secret file is missing, unreadable or wrongly
 *    permissioned: the public wiki must stay alive without SSO.
 */

$sec1035PrivateHost = 'wiki-internal.surf-thailand.com';
$sec1035PublicHosts = [
    'wiki.h3.gizmo-thailand.com',
    'wiki.surf-thailand.com',
];
$sec1035SecretFile = '/var/www/vhosts/system/wiki.h3.gizmo-thailand.com/etc/wiki-internal-oidc.php';

/**
 * Resolve the request host. Prefer the vhost-defined SERVER_NAME over the
 * client-supplied Host header; fall back to Host only when SERVER_NAME is not
 * in the allowlist. Unknown hosts get no SSO config and no $wgServer change.
 */
$sec1035Host = static function () use ($sec1035PrivateHost, $sec1035PublicHosts): string {
    $allowed = array_merge([$sec1035PrivateHost], $sec1035PublicHosts);
    foreach (['SERVER_NAME', 'HTTP_HOST'] as $key) {
        $raw = strtolower(trim((string)($_SERVER[$key] ?? '')));
        $host = (string)preg_replace('/(?::\d+)$/', '', $raw);
        if (in_array($host, $allowed, true)) {
            return $host;
        }
    }
    return '';
};

$sec1035RequestHost = $sec1035Host();
if ($sec1035RequestHost === '') {
    return; // Unknown/untrusted Host: leave LocalSettings.php defaults intact.
}

/*
 * Host-aware canonical server. Setting this to the host that was actually
 * requested avoids the old 301-to-public blocker on the private hostname.
 * Public hosts keep their own canonical URL; they never inherit private grants.
 */
$wgServer = 'https://' . $sec1035RequestHost;

if ($sec1035RequestHost !== $sec1035PrivateHost) {
    // Public surface: anonymous News stays readable. No PluggableAuth config
    // and absolutely no auto-login here ($wgPluggableAuth_EnableAutoLogin=true
    // would prevent anonymous reads and is forbidden on these hosts).
    return;
}

/* ---------------- private host only: OIDC + groupsync ---------------- */

// Keep auto-login off. Cloudflare Access (app 189b0d42, auto_redirect=true)
// performs the browser-side identity redirect; MediaWiki auto-login would
// force every anonymous view into a login and can loop on failed OIDC.
$wgPluggableAuth_EnableAutoLogin = false;
$wgPluggableAuth_EnableLocalLogin = false;
$wgPluggableAuth_EnableLocalProperties = false;

// OIDC auto-provisioning needs autocreateaccount; the spam-hardening include
// keeps createaccount=false, so only provider-authenticated users are created.
$wgGroupPermissions['*']['autocreateaccount'] = true;

// Load the auth extensions only if not already loaded by LocalSettings.php.
// PluggableAuth 7.5.0 / OpenIDConnect 7.x on MediaWiki 1.46.
if (class_exists('MediaWiki\\ExtensionRegistry')) {
    $sec1035Registry = MediaWiki\ExtensionRegistry::getInstance();
    if (!$sec1035Registry->isLoaded('PluggableAuth')) {
        wfLoadExtension('PluggableAuth');
    }
    if (!$sec1035Registry->isLoaded('OpenIDConnect')) {
        wfLoadExtension('OpenIDConnect');
    }
} else {
    wfLoadExtensions(['PluggableAuth', 'OpenIDConnect']);
}

// Fail closed: no secret file, wrong mode, non-array or missing credentials
// means SSO is simply not configured on this host (public wiki unaffected).
if (!is_file($sec1035SecretFile) || !is_readable($sec1035SecretFile)) {
    error_log('SEC-1035: OIDC secret file missing/unreadable; SSO disabled.');
    return;
}
$sec1035Mode = @fileperms($sec1035SecretFile);
if ($sec1035Mode === false || ($sec1035Mode & 0777) !== 0600) {
    error_log('SEC-1035: OIDC secret file is not mode 0600; SSO disabled.');
    return;
}
$sec1035Secrets = require $sec1035SecretFile;
if (!is_array($sec1035Secrets)) {
    error_log('SEC-1035: OIDC secret file did not return an array; SSO disabled.');
    return;
}
$sec1035Get = static function (array $secrets, string $key): string {
    foreach ([$key, strtolower($key), strtoupper($key)] as $candidate) {
        if (isset($secrets[$candidate]) && is_string($secrets[$candidate]) && $secrets[$candidate] !== '') {
            return $secrets[$candidate];
        }
    }
    return '';
};
$sec1035ClientId = $sec1035Get($sec1035Secrets, 'clientID');
$sec1035ClientSecret = $sec1035Get($sec1035Secrets, 'clientSecret');
$sec1035Provider = $sec1035Get($sec1035Secrets, 'providerURL');
if ($sec1035Provider === '') {
    $sec1035Provider = 'https://accounts.google.com/.well-known/openid-configuration';
}
if ($sec1035ClientId === '' || $sec1035ClientSecret === '') {
    error_log('SEC-1035: clientID/clientSecret absent from secret file; SSO disabled.');
    return;
}

/*
 * Use a STRING config key plus buttonLabelMessage. PluggableAuth 7.5.0 falls
 * back to RawMessage(strval($configId)), so a numeric key (0) renders the
 * literal "0" button. The MediaWiki:pluggableauth-google-label message page
 * (rev 444 on this wiki) supplies "Sign in with Google"; the string key is a
 * non-"0" fallback if that message is ever missing.
 */
$wgPluggableAuth_Config['surf-private-google'] = [
    'plugin' => 'OpenIDConnect',
    'buttonLabelMessage' => 'pluggableauth-google-label',
    'data' => [
        'providerURL' => $sec1035Provider,
        'clientID' => $sec1035ClientId,
        'clientSecret' => $sec1035ClientSecret,
    ],
    'groupsyncs' => [
        [
            'type' => 'mapped',
            'map' => [
                // Google emits no group claim; map the verified email claim.
                'inhouse' => [
                    'email' => [
                        'tonezzz@hotmail.com',
                        'tonezzzz@gmail.com',
                    ],
                ],
            ],
            /*
             * A mapped sync only mutates groups present in 'map' (inhouse),
             * so locally-assigned sysop/bureaucrat (the Ada local sysop bot)
             * are never stripped. Declared here as a defensive guard per the
             * approved design; it would also protect them if they were ever
             * added to the map. Do NOT add a syncall groupsync: its
             * locallyManaged default would be a different, broader contract.
             */
            'addOnlyGroups' => ['sysop', 'bureaucrat'],
        ],
    ],
];

/*
 * Lockdown is intentionally NOT touched here. Keep the existing read arrays
 * for Infrastructure: (3000), PrivateNews: (3002), Education: (3004) and
 * Reports: (3006): inhouse/sysop full read, members read on Education/Reports,
 * no '*' grant. Home:/Ops:/Draft: are G3 placeholders - do not create or map
 * them until Tony decides alias vs new namespace (see the Plesk runbook and
 * the SEC-1035 job SSOT).
 */
