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
| Page dumps | `~/.local/ai-hub/page-dumps/<ts>_<slug>.json` ({title,url,text,rows,captured_at}); retention: newest `MAX_DUMPS` (300) + `MAX_DUMP_AGE_MS` (30d), pruned on each write |
| Extension | unpacked from tony-dell `~/CascadeProjects/chaba/stacks/web/public/apps/ai-hub-extension` |
| Config | `~/.local/ai-hub/config.json` (`allow_hosts`, hot-reloaded); codified copy in the repo |
| Auth | `auth_token` in the **deployed** `config.json` only (0600, generated/preserved by `ansible/playbooks/aihub-bridge.yml` — never in the repo copy, which is served publicly) |

Retired 2026-12-31: the standalone `cookie-bridge` service (omen :9876) and
the extension's Chrome-cookie capture flow — NotebookLM REST moved to idc02
(`http://100.123.163.11:3011`) with master-token auth and needs no browser
cookies. The sidepanel NotebookLM section is now REST-only (list/upload/
session check against idc02).

The Chrome extension polls `GET /commands` every ~30s (chrome.alarms floor;
was 60s) plus a debounced wake on tab loads, executes each command,
and acks it (`POST /commands/ack`) with a result. Commands are consumed from
the queue, so each runs once.

## Hardening (card aihub-bridge-hardening, 2026-12-26)

- **Queue TTL**: commands older than `COMMAND_TTL_MS` (default 30 min, env
  override) are evicted by the bridge — on every `/commands` read and a
  60s sweeper — so a dead extension can't grow `commands.json` without
  bound. Queue is capped at `MAX_COMMANDS` (500). Evictions are logged and
  counted in `GET /status` → `queue.evictedTotal`.
- **Auth token**: when `auth_token` is set in the deployed config.json,
  every bridge endpoint except `/health` requires
  `Authorization: Bearer <token>` (or `?token=`). Queued commands must also
  carry `token` — the bridge drops tokenless/foreign commands. Producers
  (`aihub-cmd.py`, `aihub-credit-usage-sweep.py`, `capture_aihub_dump.py`,
  `settrade_aihub_portfolio.py`) stamp it automatically from the deployed
  config. The extension sends it from `chrome.storage.local.bridgeToken` —
  **one-time setup**: open the AI Hub sidepanel → NotebookLM → Bridge →
  "Bridge token" and paste the value from
  `~/.local/ai-hub/config.json` on tony-dell. With no token configured the
  bridge runs open exactly as before (pre-hardening compat). **As of
  2026-12-31 the deployed bridge has no `auth_token` — it runs open; the
  token activates on the next `aihub-bridge.yml` converge, which generates
  one. Until the extension's Bridge token field is filled, token-gated
  endpoints will reject it — do the sidepanel paste immediately after that
  converge.**
- **tab_match**: commands carry a `tab_match` URL-substring fallback so a
  tab that drifted off the exact path (login bounce, SPA redirect — e.g.
  SETtrade's UnauthorizedAccess) is reused instead of spawning a new tab
  per run. Adopted by the sweep targets, settrade job, and available as
  `--tab-match` on `aihub-cmd.py capture|eval|cmd` and
  `capture_aihub_dump.py`.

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
| `eval_js` | `url` or `tab_id`, `code`, `world?`, `reload?` | needs the extension's "Allow User Scripts" toggle (Chrome ≥138) and a CSP that allows it; returns `data`. `reload:true` forces `chrome.tabs.reload` + `waitForComplete` before executing (works with `tab_id` since manifest 0.4.10). |
| `click` / `fill` | `selector` or `text`, `value?` | ISOLATED world, no eval needed. |

## Wedged-tab auto-recovery (card aihub-eval-js-wedged-tab-auto-recovery, 2027-01-01)

`eval_js`/`click`/`fill` can fail with `Cannot access contents of the page.
Extension manifest must request permission...` when the tab's **renderer is
wedged** (stuck navigation/crashed page) — host permissions are fine, it is
NOT a permission loss (observed 2026-12-30 ~10:36 ICT on the wma1 tab).

- `aihub-cmd.py eval|cmd` auto-retries **once** with `reload:true` on that
  error string (fresh `-reload` command id); every CLI caller inherits it.
- `scripts/lib/settrade_api.py eval_js`, `settrade_aihub_portfolio._eval`
  (navigate-reload for pinned `tab_id`, `reload:true` otherwise), and
  `settrade-flow-capture.py` carry the same one-shot retry.
- The retry **reloads the page** — SPA state is lost; consumers that depend
  on page state (portfolio's clicked Portfolio view) must re-drive the UI.
- Bridge note: `cmd.reload` was silently ignored when `tab_id` was set
  before manifest 0.4.10 — the unpacked extension needs a manual reload in
  `chrome://extensions` to pick up `background.js` changes.

## Extension-silent failure mode (2026-01-02, manifest 0.4.11)

Distinct from the wedged-tab error: the whole extension can stop polling —
`pollCommands` early-returns forever if a command handler promise never
settles (`commandBusy` stuck `true`). Observed 2026-01-01 08:58 ICT →
2026-01-02: Chrome restarted, last `/config` poll 08:58:09, then ZERO
extension signals for ~27h while the bridge stayed healthy — every
eval_js producer timed out. The bridge watchdog logs `chrome up but
extension silent` hourly but cannot fix it (needs `chrome://extensions`
reload or Chrome restart on the host).

- manifest 0.4.11: `pollCommands` races each handler against
  `COMMAND_TIMEOUT_MS` (default 120s, per-command `timeout_ms` override
  clamped 10–240s) — a hung handler now acks an error result and the loop
  keeps draining instead of dying silently.
- Diagnose: `journalctl --user -u ai-hub-page-dump.service | grep watchdog`
  and check `/status` → `watchdog.lastExtensionPoll`/`extensionAlive`.
  Real extension signals are `GET /config`, `POST /commands/ack`,
  `POST /page-dump` — bare `GET /commands` polls are NOT proof of life
  (the credit-usage sweep also calls it).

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

## Colab lane (added 2026-12-23, OPS-3161)

`colab.research.google.com` is already allowlisted (manifest host_permissions
+ live `allow_hosts` on tony-dell) and the dell Chrome profile is signed in
as the Colab account. Verified live: `navigate_capture` on the
ada-nest-job-console notebook returns full UI text; `click` resolves
shadow-pierced text matches; `eval_js` is **CSP-blocked** on Colab
(`unsafe-eval` not allowed) and even the USER_SCRIPT world cannot see page
globals like `window.colab` — so kernel state is NOT reachable through
this lane.

What AI Hub *can* do on Colab: navigate, capture page text (notebook pages
yield rich text; the SPA homepage needed the 0.4.7 shadow-DOM fix in
`extractPage`), click/fill by selector or visible text — enough for
Connect-button nudges, dialogs, and quota/session pages the notebook JS
API can't see.

Usage through the single door — `mcp-colab.colab_ui(action, ...)` wraps
`aihub-cmd.py cmd <action>`; raw form:

```bash
scripts/ops/aihub-cmd.py cmd navigate --url https://colab.research.google.com/...
scripts/ops/aihub-cmd.py cmd click --url <notebook-url> --text "Connect"
scripts/ops/aihub-cmd.py cmd navigate_capture --url <notebook-url> --slug colab-nb
```

Division of labor (see `colab-mcp-jobs.md` lane map): runtime lifecycle +
kernel cells stay on playwright-CDP (`colab-t4-connect.service`) and
`colab-mcp`; the pack queue stays on `mcp-colab`; AI Hub is the fallback
"eyes and simple hands" for Colab UI surfaces.
