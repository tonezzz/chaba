<?php
/**
 * H3 MediaWiki hardening include - DRAFT
 * Date: 2026-11-23
 *
 * Bootstrap once in LocalSettings.php (near end, before wfLoadSkin/extensions
 * conflicts are considered):
 *   require_once __DIR__ . '/LocalSettings.h3-hardening.php';
 *
 * Then manage this file via Ansible/git deploy. Review before applying.
 */

/* Cloudflare trusted proxies - VERIFY CURRENT CIDRs before deploy */
$wgUseCdn = true;
$wgCdnServersNoPurge = array_unique(array_merge($wgCdnServersNoPurge ?? [], [
    '173.245.48.0/20','103.21.244.0/22','103.22.200.0/22','103.31.4.0/22',
    '141.101.64.0/18','108.162.192.0/18','190.93.240.0/20','188.114.96.0/20',
    '197.234.240.0/22','198.41.128.0/17','162.158.0.0/15','104.16.0.0/13',
    '104.24.0.0/14','172.64.0.0/13','131.0.72.0/22',
    '2400:cb00::/32','2606:4700::/32','2803:f800::/32','2405:b500::/32',
    '2405:8100::/32','2a06:98c0::/29','2c0f:f248::/32',
]));

/* Confirmed decision 2026-11-23: disable anon editing/account creation */
$wgGroupPermissions['*']['edit'] = false;
$wgGroupPermissions['*']['createpage'] = false;
$wgGroupPermissions['*']['createtalk'] = false;
$wgGroupPermissions['*']['move'] = false;
$wgGroupPermissions['*']['upload'] = false;
$wgGroupPermissions['*']['createaccount'] = false;

$wgAutoConfirmAge = 4 * 24 * 3600;
$wgAutoConfirmCount = 10;
$wgGroupPermissions['user']['createpage'] = false;
$wgGroupPermissions['autoconfirmed']['createpage'] = false;
$wgGroupPermissions['autoconfirmed']['move'] = false;

/* Bundled extensions - ensure not already loaded elsewhere before enabling */
wfLoadExtensions([
    'AbuseFilter',
    'SpamBlacklist',
    'TitleBlacklist',
    'Nuke',
    'ConfirmEdit',
    'ConfirmEdit/QuestyCaptcha',
]);

$wgGroupPermissions['sysop']['abusefilter-modify'] = true;
$wgGroupPermissions['sysop']['abusefilter-view-private'] = true;
$wgGroupPermissions['sysop']['abusefilter-modify-restricted'] = true;
$wgGroupPermissions['sysop']['abusefilter-revert'] = true;
$wgGroupPermissions['sysop']['abusefilter-log'] = true;
$wgGroupPermissions['sysop']['abusefilter-log-detail'] = true;
$wgGroupPermissions['*']['abusefilter-view'] = false;
$wgGroupPermissions['*']['abusefilter-log'] = false;
$wgAbuseFilterActions = [
    'throttle' => true, 'warn' => true, 'disallow' => true,
    'blockautopromote' => true, 'block' => true, 'rangeblock' => false,
    'degroup' => true, 'tag' => true,
];
$wgAbuseFilterBlockDuration = '24 hours';
$wgAbuseFilterAnonBlockDuration = '24 hours';

$wgCaptchaClass = 'QuestyCaptcha';
$wgCaptchaQuestions = [
    'What project is this wiki part of?' => [ 'gizmo', 'Gizmo', 'h3 gizmo', 'H3 Gizmo' ],
    'What is the protected namespace for lessons (name only)?' => [ 'Education', 'education' ],
];
$wgCaptchaTriggers['edit'] = false;
$wgCaptchaTriggers['create'] = true;
$wgCaptchaTriggers['sendemail'] = true;
$wgCaptchaTriggers['addurl'] = true;
$wgCaptchaTriggers['createaccount'] = true;
$wgCaptchaTriggers['badlogin'] = true;
$wgCaptchaTriggers['badloginperuser'] = true;
$wgGroupPermissions['sysop']['skipcaptcha'] = true;
$wgGroupPermissions['autoconfirmed']['skipcaptcha'] = true;

$wgTitleBlacklistSources = [
    [ 'type' => 'localpage', 'src' => 'MediaWiki:Titleblacklist' ],
    [ 'type' => 'localpage', 'src' => 'MediaWiki:Titleblacklist-custom-spam' ],
    [ 'type' => 'url', 'src' => 'https://meta.wikimedia.org/w/index.php?title=Title_blacklist&action=raw' ],
];
$wgTitleBlacklistUsernameSources = '*';
$wgBlacklistSettings = [ 'spam' => [ 'files' => [] ] ];

$wgApplyIpBlocksToXff = true; // only safe with correct UseCdn/CdnServersNoPurge
