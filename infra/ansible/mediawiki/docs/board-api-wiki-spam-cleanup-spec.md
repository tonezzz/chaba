# Board-API spec draft: wiki spam cleanup

**Status:** Draft proposal. Implement on board-api host (owns secrets/audit), not in agent.

## Goal
Allow hands-off, audited cleanup of confirmed spam pages without exposing raw MediaWiki admin credentials to agents.

## Endpoint (proposed)
`POST /wiki/spam-cleanup` (or `/wiki/admin` with `op=spam_cleanup`)

## Request
```json
{
  "op": "delete_spam_pages",
  "titles": ["Wayforge Quantitative Telemetry Corpus 5045"],
  "manifest_path": "optional/server-side/path/or/id",
  "reason": "confirmed spam cleanup 2026-11-23",
  "dry_run": true,
  "confirmed": false,
  "from": "iceman-free"
}
```

## Rules / guardrails
- `dry_run` defaults to `true`.
- Real deletion requires `dry_run:false` and `confirmed:true`.
- Only allowlisted namespaces by default (main namespace only for this cleanup).
- Title must exist and be matched by vetted manifest or strict server-side pattern; reject arbitrary titles unless explicitly authorized.
- Refuse protected/system pages, non-spam namespaces, or titles outside manifest in MVP.
- Use MW bot/admin creds from server secret store; agent never receives creds.
- Audit every run: who, when, reason, titles, per-page result, dry_run/confirmed flags.
- Return per-page receipts: `deleted|missing|would_delete|skipped|failed`.

## Response
```json
{
  "ok": true,
  "dry_run": true,
  "results": [
    {"title": "...", "status": "would_delete", "pageid": 123}
  ]
}
```

## Implementation notes
- Reuse board-api auth/lock/audit patterns.
- MW API flow: login/csrf token (bot password) -> delete/revision check -> receipt.
- Optional precheck: page must be anon-created and match known spam signature.
- Add `block_user` only as separate, stricter op with human confirmation.

## Why this over raw creds
Centralizes secrets, audit, rate limits, and safety checks; gives agents a narrow, idempotent capability.
