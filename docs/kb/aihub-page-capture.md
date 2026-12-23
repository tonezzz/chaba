# AI Hub browser captures (logged-in dashboard state for any session)

How to pull current state from a logged-in web dashboard (OpenRouter keys,
credits, cloud consoles) without any session ever holding credentials.
Bridge host: **tony-dell**; helper: `scripts/ops/aihub-cmd.py`.

## Components

| Piece | Where |
|---|---|
| Bridge service | `ai-hub-page-dump.service` (user unit, tony-dell) → `~/.local/ai-hub/page-dump-bridge.mjs`, `http://127.0.0.1:9876` |
| Command queue | `~/.local/ai-hub/commands.json` (bridge-owned) |
| Results | `~/.local/ai-hub/command-results.json`, served by `GET /status` |
| Page dumps | `~/.local/ai-hub/page-dumps/<ts>_<slug>.json` ({title,url,text,rows,captured_at}) |
| Extension | unpacked from tony-dell `~/CascadeProjects/chaba/stacks/web/public/apps/ai-hub-extension` |
| Config | `~/.local/ai-hub/config.json` (`allow_hosts`, hot-reloaded); codified copy in the repo |

The Chrome extension polls `GET /commands` every 60s, executes each command,
and acks it (`POST /commands/ack`) with a result. Commands are consumed from
the queue, so each runs once.

## Reaching a new site (both gates required)

1. Add the host to `allow_hosts` in `~/.local/ai-hub/config.json`
   (hot-reloads; keep the repo copy in sync).
2. Add `https://<site>/*` to the extension `manifest.json`
   `host_permissions`, bump `version`, sync the checkout on tony-dell, then
   reload the extension in `chrome://extensions` ("Update" button; a plain
   browser restart is NOT enough). The page must be reloaded after.

## Command actions

| Action | Fields | Notes |
|---|---|---|
| `navigate_capture` | `url`, `slug?` | opens/finds the tab and dumps the page. **Preferred** — no eval, immune to CSP. |
| `navigate` | `url`, `new_tab?`, `active?` | open/goto only. |
| `eval_js` | `url` or `tab_id`, `code`, `world?` | needs the extension's "Allow User Scripts" toggle (Chrome ≥138) and a CSP that allows it; returns `data`. |
| `click` / `fill` | `selector` or `text`, `value?` | ISOLATED world, no eval needed. |

## Usage

```bash
# capture a page (waits up to --timeout for the 60s poll + ack):
scripts/ops/aihub-cmd.py capture --url https://openrouter.ai/workspaces/default/keys --slug or-keys

# parse the newest dump (on tony-dell) with redaction, filtered:
scripts/ops/aihub-cmd.py parse --dump /home/tony/.local/ai-hub/page-dumps/<ts>_or_keys.json --grep 'key|limit|usage|week|\$'

# eval_js example:
scripts/ops/aihub-cmd.py eval --url https://example.com --code '(() => document.title)()'
```

## Discipline

- **Never quote a raw dump.** Captures can contain secret metadata (or, on a
  badly-designed page, values). Parse through `aihub-cmd.py`, which redacts
  `sk-or-v1-*` and long token-shaped strings.
- Captures are `sensitivity: private` data assets (`ssot.data-catalog.yml`
  `ai-hub-captures`); keep them on owned hosts.
- Dashboard inventory is volatile state: record it with `as_of` dates and a
  refresh recipe (see `chaba-lessons` topic `openrouter-key-inventory`), not
  as a copied SSOT body.

## History

- 2026-12-20: openrouter.ai enabled (allow_hosts + manifest 0.4.6); first
  OpenRouter key inventory captured; helper `aihub-cmd.py` added.
