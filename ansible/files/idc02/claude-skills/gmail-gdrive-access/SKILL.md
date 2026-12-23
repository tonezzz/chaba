---
name: gmail-gdrive-access
description: Interim access path to Tony's Gmail and Google Drive from ada-ocb/OpenCode sessions on idc02 — doc-archive drive door plus ssh tony-dell gmail CLI. Use when asked to search/read Drive files or Gmail. Superseded once ADA-2590 lands native tools.
---

# Gmail + GDrive access (interim, card ADA-2590 pending)

There are NO first-class gmail/gdrive tools in ada-control. Use bash.

## Google Drive — doc-archive door (works today, verified 2026-12-15)

Service: `http://100.102.134.91:11025` (idc03 tailnet). Auth: `X-API-Key`.

```bash
set -a; . ~/.config/secrets/ada-lab.env; set +a   # provides DOC_ARCHIVE_API_KEY + DOC_ARCHIVE_URL
B="$DOC_ARCHIVE_URL"
curl -s -H "X-API-Key: $DOC_ARCHIVE_API_KEY" "$B/v1/drive/search?q=<query>&limit=10"
curl -s -H "X-API-Key: $DOC_ARCHIVE_API_KEY" "$B/v1/drive/file/<file_id>"
```

- `GET /health` → `{"ok":true,"drive":"reachable"}`
- search returns file ids/names/links; `file/<id>` returns metadata/content.
- PUT `/v1/drive/file/<id>` updates content in place (google-native types refused, 25MB cap) — confirm with user before writing.
- `DOC_ARCHIVE_URL` in ada-lab.env is ansible-managed (host_vars/idc02/secrets-config.yml, declared 2026-12-18) — it tracks the live doc-archive endpoint; no hardcoded IP needed.

## Gmail — via ssh tony-dell (no local token on idc02)

Token `~/.config/secrets/ada-gmail-token.json` lives on tony-dell (and idc03) only.
Subcommands are HYPHENATED and use `--max`, not `--limit` (verified 2026-12-15):

```bash
ssh -o BatchMode=yes tony-dell 'python3 ~/CascadeProjects/chaba/scripts/gmail.py mail-list --max 10'
ssh -o BatchMode=yes tony-dell 'python3 ~/CascadeProjects/chaba/scripts/gmail.py mail-list --unread --max 10'
ssh -o BatchMode=yes tony-dell 'python3 ~/CascadeProjects/chaba/scripts/gmail.py mail-search -q "from:bank newer_than:7d" --max 10'
ssh -o BatchMode=yes tony-dell 'python3 ~/CascadeProjects/chaba/scripts/gmail.py mail-read <msg_id>'
```

Other verbs: `whoami`, `mail-mark-read`, `mail-archive`, `mail-trash`, `mail-send`, `label-list`. Run `gmail.py <cmd> --help` if unsure — do NOT guess flags.

- Read-only verbs (list/search/read) are safe. `mail-send`/`mail-mark-read`/`mail-archive`/`mail-trash` mutate a real mailbox — always confirm with the user first.
- If auth fails with invalid_grant: the OAuth app is in Testing mode and the refresh token expired (7-day lifetime) — report it; re-consent needs `scripts/ada/gmail-auth.py` interactively on tony-dell.

## Rules

- Drive reads: go ahead. Drive writes / gmail mutations: confirm first (owner-tier).
- Never print or copy tokens/keys into replies or files.
- This is a workaround — native `drive.*`/`gmail.*` tools are coming via card ADA-2590.
