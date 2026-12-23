# Dispatch outcome — nesttools-antigravity-decide (OPS-1927)

## What was done

**Option A (wire-readonly, per Tony's board answer) — surface wired, bench blocked on auth.**

1. **New read-only MCP server** `mcp-servers/agy-readonly/server.py` — dependency-free
   newline-JSON-RPC stdio server (same pattern as `scripts/mcp_debug/server.py`),
   three `--surface` modes, read-only *by construction* (no write tools exist):
   - `ssot` → `ssot_grep`/`ssot_read` over `docs/ssot` in the local chaba checkout
   - `board` → `board_get`, GET-only allowlist (`/card/<id>`, `/queue`, `/cards`, `/host-status`)
     against `https://idc03.taila0626a.ts.net:10000`
   - `mddb` → `mddb_search`/`mddb_vector_search` against `http://100.102.134.91:11023/v1`
     (tailnet-unauthenticated HTTP API — deliberately NOT the `:9000/mcp` X-API-Key
     surface, which carries `add_document`/`delete_document`; agy has no fleet identity,
     SEC-1926 pending).

2. **Deployed + registered on mn01**: `~/.local/share/agy-readonly/server.py`,
   `agy mcp add` ×3 (ssot/board/mddb). `agy mcp list` shows all enabled; agy enumerated
   and cached all 5 tool schemas under `~/.gemini/antigravity-cli/mcp/`. Each tool was
   exercised directly over JSON-RPC (live board card read, ssot grep hit, mddb lesson hit).

3. **Registry updated**: `ssot.tools.yml` — antigravity lane note rewritten, inventory
   source line updated, 3 new provider rows (`mcp.agy_ssot`, `mcp.agy_board`, `mcp.agy_mddb`),
   coverage 118→121.

4. **Job doc**: `docs/ssot/jobs/devnest/2026-12-06-antigravity-agy-readonly-mcp-mn01.yml`.

## Blocker (needs Tony — board request raised)

agy has **never completed Google sign-in** (the 2026-10-26 eval's OAuth paste is still
pending). `agy --print`/`agy models` fail "authentication required". Findings:

- `agy acp` (ACP stdio, v1.5.25) exposes `authMethods`; `gemini-api-key` auth **works
  headless** — but every fleet Gemini key fails at generation: all 6 non-empty
  `GEMINI_FREE_KEYS_*` → 429 free-tier quota saturated; `GEMINI_API_KEY_PAID` → 402
  credits depleted; `AGY_LLM_GATEWAY_*` envs don't bypass consumer auth.
- **`agy acp --login` is the headless OAuth path** — prints the URL, waits for the code
  on stdin. A live tmux session `agy-login` on mn01 holds a fresh PKCE-bound URL
  (posted to card comms). Once Tony pastes the code, token persists and the bench
  (`mn01:~/.local/share/agy-readonly/acp_bench.py`) runs unattended.
- TUI under plain tmux renders blank (unanswered terminal queries); the CRD XFCE :20
  terminal path from the IDE eval also still works.

## Verify

- `ssh mn01 '~/.local/bin/agy mcp list'` → 3 enabled stdio servers
- `ls ~/.gemini/antigravity-cli/mcp/*/` on mn01 → 5 tool-schema JSONs
- After sign-in: `ssh mn01 'set -a;. ~/.config/secrets/<key>.env; python3 ~/.local/share/agy-readonly/acp_bench.py "…"'`

lessons:
- `agy acp --login` gives a headless OAuth URL+paste flow — no TUI/CRD needed; keep the process alive (PKCE-bound) until the code arrives.
- `agy acp` `authenticate{methodId:"gemini-api-key",_meta:{apiKey}}` + `session/new` works headless and lists models — a clean probe path when consumer OAuth is unavailable.
- Fleet free-tier Gemini keys were ALL 429-saturated and the paid key 402-depleted on 2026-12-06 — check quota before planning any Gemini-API-key-dependent work.
- Plain-scalar YAML in ssot files breaks on `word: ` inside list items — quote or use dashes (hit twice in ssot.tools.yml/job doc).
- Read-only MCP for an untrusted-identity lane is easiest as a purpose-built stdio shim over already-read surfaces (board-api GET allowlist, MDDB :11023 HTTP, local repo grep) — avoids handing out write-capable keys.
