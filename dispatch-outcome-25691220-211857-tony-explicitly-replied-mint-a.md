# Dispatch outcome — ada-phone-mint-pairing-invite

**Verdict: DONE — chaba-phone paired to Ada voice (ada-ha-tony).** Invite
minted for `user-tony-phone` (person=Tony, ha_person=person.tony),
approved as owner-requested, opened on the phone via adb VIEW intent
through the tailnet mount — no API key, invite token, or invite URL ever
appeared in card comms, shell output, or this doc.

## What was done (all privileged work over ssh idc03 from tony-dell)

1. **Recon:** invite contract per `docs/kb/ada-member-invite.md` —
   `POST /api/auth/invites` mints a pending key + persistent `/i/<tok>`
   landing; `POST /api/auth/keys/{name}/approve` clears the gate; member
   redeem is `POST /api/invite/<tok>/redeem` (TOFU device bind). Live
   check: `tailscale serve` on idc03 maps
   `https://idc03.taila0626a.ts.net/apps/ha/ada-tony` → `127.0.0.1:8002`
   with prefix stripped; mount `/api/health`=200, `/i/<bad>`=404.
2. **State check:** `GET /api/auth/keys` — `user-tony-phone` absent →
   fresh mint (not a re-pair; no unrelated keys touched).
3. **Mint:** `POST /api/auth/invites` `{name:user-tony-phone,
   person:Tony, ha_person:person.tony, path:/apps/ha/ada-tony}` →
   `status:pending`, `ha_person_exists:true`. Response captured to
   `~/.local/state/ada-phone-invite.resp.json` (0600) on idc03; only
   redacted fields printed.
4. **Approve:** `POST /api/auth/keys/user-tony-phone/approve` →
   `{"ok":true,"status":"issued"}`.
5. **Route verify:** `GET
   https://idc03.taila0626a.ts.net/apps/ha/ada-tony/i/<tok>` → HTTP 200
   (status code only; token never echoed).
6. **Open on phone:** idc03 `~/platform-tools/adb`, endpoint
   `100.92.65.6:5555` (from `~/.local/state/phone-watchdog.adb-endpoint`)
   → `am start -a android.intent.action.VIEW -d <invite URL>` with the
   URL passed via shell variable; `am start` output sed-redacted.

## Verification (consumer proof, not just producer)

- ada-ha-tony journal, client `100.92.65.6` (the phone): `GET /i/<tok>`
  200 → `POST /api/invite/<tok>/redeem` 200 (`invite redeemed:
  name=user-tony-phone`) → `GET /` 200 + full PWA asset chain
  (`/manifest.json`, `/static/style.css`, `/app.js`, `/jev-client.js`,
  transformers.js). `dumpsys` topResumedActivity = Chrome.
- Post-redeem key state: `user-tony-phone` issued, person=Tony,
  ha_person=person.tony, device TOFU-bound, invited+claimed=true,
  issued=2026-12-20.
- Hygiene: `~/.local/state/ada-phone-invite.*` removed after use.

## Result / manual steps

- Key name: `user-tony-phone` — approved: **yes** — opened-on-phone:
  **yes** — manual tap still needed: **none for use** (Ada PWA is loaded
  in Chrome with key+session in localStorage). Optional: Add-to-Home-
  Screen for a home-screen icon (PWA icons branch still undeployed —
  explicitly out of scope per card).
- Note: invite links are persistent bearer secrets — the link itself
  still resolves, but redeem is now device-bound to the phone; a forwarded
  link cannot redeem elsewhere (403). Rotate via
  `POST /api/auth/invites/user-tony-phone {rotate:true}` if ever needed.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. ssh tony-dell->idc03; mint/rotate invite for user-tony-phone person=Tony via ada-ha-tony admin config; re-pair flow if live; don't revoke unrelated keys"
    status: done
    note: "name absent -> POST /api/auth/invites minted pending (person=Tony, ha_person=person.tony); no other keys touched"
  - item: "2. Approve pending key as owner-requested; never print/persist raw key, invite token, full URL, or admin key in comms/logs"
    status: done
    note: "POST /api/auth/keys/user-tony-phone/approve -> issued; secrets only in 0600 state files, removed after; comms redacted"
  - item: "3. Verify invite landing via phone-visible tailnet mount /apps/ha/ada-tony/i/<token>"
    status: done
    note: "GET through mount returned HTTP 200; bad-token control returned 404 earlier"
  - item: "4. adb VIEW intent on chaba-phone without echoing URL in output/comms"
    status: done
    note: "am start VIEW delivered (rc=0); URL passed via var/file, output sed-redacted; journal proves phone loaded page"
  - item: "5. Report redacted status: key name, approved, opened-on-phone, manual tap needed; coordinate via parent session if open fails"
    status: done
    note: "card comms + this doc carry redacted status only; open succeeded so no escalation needed"
```

## Deliverables / trail

- Jobs record: `docs/ssot/jobs/ada/2026-12-20-ada-phone-pairing-invite.yml`
- Card comms: progress + final redacted summary posted via board-api.
- No code commits, no pushes, no deploys — host operation only.

lessons:
- ada-ha-tony invite API lives in ada-voice `pwa_server.py` (`/api/auth/invites`, `/api/auth/keys/{name}/approve`, `/i/{tok}`, `/api/invite/{tok}/redeem`); auth = `x-api-key` admin key from `~/.config/secrets/tony-ha/backend.env` on idc03 (unit EnvironmentFile, NOT ada-ha-tony.env).
- `tailscale serve` on idc03 strips the `/apps/ha/ada-tony` mount prefix → app sees `/i/<tok>`; pass `path:"/apps/ha/ada-tony"` in the invite POST so the returned invite_url is mount-relative.
- `adb shell am start` on chaba-phone can make subsequent adb calls in the same ssh session return nothing — run the intent, then verify state (journal/dumpsys) in a separate ssh call.
- uvicorn access log prints full request paths incl. invite tokens — when tailing journals for verification, sed-redact `/api/invite/` and `/i/` segments, not just `/i/`.
