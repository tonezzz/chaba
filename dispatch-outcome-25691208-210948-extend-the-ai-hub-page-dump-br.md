# Dispatch outcome — aihub-command-channel-hands

## What changed

Extended the AI Hub page-dump bridge command channel beyond `navigate_capture`
so hosts without a CDP Chrome can drive a real signed-in browser (the Colab
revive motivation). All actions keep the `allow_hosts` + manifest
`host_permissions` double gate, ack every command, and run on the existing
60s poll.

**`stacks/web/public/apps/ai-hub-extension/background.js`**
- New command actions dispatched via `COMMAND_ACTIONS`:
  - `navigate` — open/goto only (`url`, `new_tab`, `tab_id`, `active`); returns
    final URL + `tab_id`.
  - `eval_js` — `code` string evaluated for its completion value; result
    returns as `data` in the ack. In-scope helpers `deepQuery`,
    `deepQueryAll`, `findByText` pierce open shadow roots (playwright
    evaluate()-style patterns for Colab). Function values are invoked,
    promises awaited, DOM nodes become `{__dom_node,__text}`, output is
    JSON-safe with size caps.
  - `click` / `fill` — by `selector` OR `text`; fill requires `value`.
    Text matching picks the shortest visible match (clickable wins ties);
    fill prefers label/placeholder/name matches on editable elements and
    uses the native-setter + input/change trick (React-safe), covering
    input/textarea/select/contenteditable.
- Shared `commandTab()` resolver: `tab_id` targets a specific tab, else
  find-by-host+path or create; `settle_ms` (default 1000, cap 15000),
  `reload`, `active` options; the tab's **live** URL is re-checked against
  `allow_hosts` before any injection.
- Unknown actions are acked `error` (previously they were skipped forever
  and would rot in the queue).
- `navigateAndCapture` refactored onto the same helpers — behavior
  unchanged.

**eval_js world lanes** (the non-obvious part): ISOLATED world CSP forbids
`eval()` outright and MAIN world eval follows the page CSP, so eval_js does
*not* use `scripting.executeScript` in ISOLATED. Primary lane is
`chrome.userScripts.execute` (Chrome 135+) in the USER_SCRIPT world —
exempt from page CSP, awaits promises — after `configureWorld` with
`unsafe-eval`. Fallback is `world:"MAIN"` for CSP-lenient pages or when
`chrome.userScripts` is unavailable. `click`/`fill` need no eval and stay
on ISOLATED — they work without the toggle. USER_SCRIPT doesn't share page
JS globals; `"world":"MAIN"` on the command reaches them.

**`page-dump-bridge.mjs`** — `/commands/ack` now persists `data` and
`tab_id` in command-results.json, capping stored `data` at 64KB.

**`manifest.json`** — version 0.4.4 → 0.4.5 (the documented reload path),
added `userScripts` permission and explicit `colab.research.google.com`
host_permission (already covered by `*.google.com`; explicit for clarity).

**`page-dump-bridge.config.json`** — `allow_hosts` gained
`colab.research.google.com` (codified; takes effect on next
`aihub-bridge.yml` converge — config is hot-read, bridge restart only
needed for the .mjs change which the playbook handles).

**`AGENTS.md`** — learned-section updated with the new actions, targeting
fields, and the eval_js world-lane/toggle details.

**`docs/ssot/jobs/infrastructure/2026-12-08-aihub-command-channel-hands.yml`**
— full runbook: command schema, world lanes, deploy steps, toggle
requirement, verification.

## Result / how to verify

- `node --check` clean on both JS files; JSON validated.
- Bridge smoke-tested on a scratch HOME: enqueue → `GET /commands` →
  `POST /commands/ack` → `/status` roundtrip confirmed `data`/`tab_id`
  passthrough and the 64KB truncation.
- `aiHubPageCommand` exercised in real headless Chrome (playwright-core +
  system google-chrome): **19/19 checks pass** — eval ops, shadow-DOM
  piercing for deepQuery/findByText/click/fill, error paths, and the
  userScripts wrapped-injection string producing valid JS.

## Deploy notes (NOT done — needs approval/ops)

1. `ansible-playbook playbooks/aihub-bridge.yml --limit tony-dell` (bridge
   restart for page-dump-bridge.mjs; config.json hot-read regardless).
2. Repo-sync the extension checkout on each host + chrome://extensions
   "Update" (SW ScriptCache staleness — plain restart is not enough).
3. **Chrome ≥138 only:** flip "Allow User Scripts" on the extension's
   details page per profile — until then `chrome.userScripts` is undefined
   and eval_js falls back to MAIN world (fails on CSP-strict pages like
   Colab). Chrome <138 needs only Developer mode, already on for the
   unpacked extension. click/fill/navigate are unaffected by the toggle.
4. Live-fire a Colab sequence to prove the lane: `navigate` → `click
   text:"Connect"` → `eval_js` run-cells.

## lessons:

- `pkill -f <pattern>` inside an exec command matches the calling shell's
  own cmdline and kills it mid-script — kill by PID or use a pattern that
  can't match the shell (cost me a confused cleanup pass; real bridge was
  unaffected, verified via /health startedAt).
- A backgrounded `cd X && cmd &` list runs `cd` only in the subshell —
  foreground `$PWD`-relative paths land in the wrong directory (test HOME
  ended up at worktree root).
- MV3 `chrome.scripting.executeScript` ISOLATED world CSP blocks `eval()`;
  arbitrary-code lanes need `chrome.userScripts.execute` (USER_SCRIPT
  world, Chrome 135+, per-profile toggle on Chrome ≥138) or MAIN world
  (page CSP permitting). `configureWorld({csp:"script-src 'unsafe-eval'"})`
  is required for eval inside USER_SCRIPT.
