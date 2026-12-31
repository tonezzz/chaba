---
category: operations
---

# Browser tool selection — blood-browser vs playlive vs Playwright

**Status:** verified 2026-12-31 (card `eval-blood-browser`, DEV-3779).
Catalog of record: `docs/ssot/infrastructure/ssot.tools.yml` rows
`mcp.blood-browser` and `mcp.playlive`;
`docs/ssot/infrastructure/ssot.mcp.yml` `servers.blood-browser`.

## The tools

| Tool | What it is | Surface |
|---|---|---|
| **blood-browser** | Headless browser written from scratch in Blood (Context.dev) — no Chromium, ~26MB single binary, ~8MB RSS | MCP (25 tools) on devin agent-lanes; CLI (`html`/`text`/`markdown`/`screenshot`/`extract`/`eval`/`pdf`/`run`/`agent`/`serve` REST+CDP+WebDriver+MCP-HTTP) |
| **playlive** | Session daemon over real Chrome/Chromium, MCP-fronted (`playlived`) | MCP `mcp.playlive` (14-tool interactive allowlist, 13-tool unattended shadow minus `playlive_eval`) |
| **Playwright** | Full browser-automation library (node `playwright` in repo `node_modules`, python package not installed on dell) | Library — scripts, not an agent tool |
| **Real Chrome** | The compat floor — logged-in profiles, extensions | Manual / chrome-devtools paths |

## Decision table

| Need | Use | Why |
|---|---|---|
| Agent browsing/scraping inside a Devin session | **blood-browser** MCP | Zero install (npx-pinned `@context-dot-dev/blood-browser@0.1.13`), fast (~40ms simple renders), structured `extract`, live on tony-dell + tony-omen |
| JS-rendered page → text/markdown/JSON/screenshot, one shot | **blood-browser** CLI or MCP read tools | Cheapest path that runs JS |
| Multi-step automation script (`goto`→`fill`→`click`→assert) | **blood-browser `run file.js`** or **Playwright** | `run` covers most flows; Playwright when its richer API is needed |
| Existing Playwright/Puppeteer script | **blood-browser via CDP** — `blood-browser serve --cdp --port <high>` + `chromium.connectOverCDP` | Verified end-to-end 2026-12-30; swap the endpoint, keep the code. Fall back to real Playwright+Chrome on compat edge cases |
| Needs **login/session state**, a real Chrome profile, or extensions | **playlive** | It IS Chrome — cookies, logged-in sessions, HA dashboards behind auth |
| Credential entry | **blood-browser `--secret NAME=origin`** or playlive profile | Blood refuses literal passwords (env-bound secrets only); after secret use it drops evaluate/images/scripts for the session (anti-exfiltration, by design) |
| Heavy/complex automation, file uploads, exotic waits | **Playwright** | Most mature API (`page.url`, `waitFor`, network interception, trace) |
| One-off agent task ("go check X") | **blood-browser MCP** tools; `agent` CLI mode exists but is excluded from the MCP surface (it can drive a model loop) | — |

## Rules of thumb

1. **Default to blood-browser** for read/scrape/extract — lightest thing that runs JS.
2. **Escalate to playlive** when you need *your* browser state: logins, sessions, authenticated dashboards.
3. **Escalate to Playwright** when blood-browser's API gaps bite (no `page.url`/`page.text` methods — use `evaluate`/`extract`/`markdown`; `wait()` not `waitFor`) or an existing script already uses it.
4. **Real Chrome/playlive is the compat floor** — anything failing everywhere else lands there.

## Verified capabilities (2026-12-30/31, v0.1.13)

- Render/extract/screenshot/eval on JS-heavy pages (TradingView SPA quote extraction via MCP `evaluate` — PTT 38.7 THB live)
- REST `serve` (`/v1/*` + `/health` + `/metrics`, worker pool, ~40ms/render)
- MCP stdio + streamable HTTP `/mcp`; Playwright `connectOverCDP` end-to-end
- `run` mode full login flow (secret-bound password fill)
- Tailnet HTTPS internal endpoints work (board-api `/health` fetched fine)

## Gotchas

- `--tools` names must be **MCP tool names** exactly — CLI render names (`text`, `pdf`, `metadata`, `tables`) are NOT MCP tools and kill the server at startup. Valid set: the 25 names in `tools/list` (see `ssot.mcp.yml` notes).
- Ports 9222/9224 on tony-dell are already taken by other debuggers — use high ports for `serve --cdp/--mcp`.
- Pre-alpha, TLS unaudited — lane-local tooling, not for credentialed production automation yet.
- Platform: Linux x64 AVX2 / Armv8.2, macOS arm64; no ARMv8.0, Windows needs WSL.

## Related

- `docs/kb/playwright-vs-playlive.md` (+ `-comparison`, `-operations`, `-setup`) — the older two-way comparison this extends to three
- `docs/kb/playlive-authentication.md` — session/auth model for the Chrome path
- Card `eval-blood-browser` (done) — full eval evidence + attachments
