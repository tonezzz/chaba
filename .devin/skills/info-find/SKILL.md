---
name: info-find
description: Unified information-finding flow for any project. Routes across SSOT/code, MDDB semantic docs + declared-source fanout, the board-api ansible catalog, policy-allowlisted MCP discovery, service-health files, and web/GitHub precedent — ranked, cited results.
allowed-tools:
  - exec
  - grep
  - read
  - mcp_call_tool
  - mcp_list_tools
  - find_file_by_name
  - ask_user_question
  - web_search
  - webfetch
triggers:
  - user
  - model
---

Unified information-finding flow for `chaba`, `trade`, and any other project in the workspace.

> Consolidated 2026-12-30 (OPS-3746): the canonical planner + local
> source adapters live at `scripts/devnest/info_find.py` — the same
> engine the portable `.agents/skills/info-find/` skill and the
> read-only OpenCode lane use. `info-find.mjs` in this folder is now a
> thin wrapper that delegates to it; there is ONE routing table and ONE
> audit contract. This file holds the Devin-side execution notes only.

1. Capture the query
   - Prefer an argument or the user message. If missing, prompt for it.

2. Determine the session and project
   - Session: `DEVIN_SESSION_ID` env, else pid. The script resolves both
     itself; pass `--session <id>` only to share a session's cache.
   - Project: repo basename (worktrees resolve to the main checkout).
   - Cache/audit: `~/.cache/devin/info-find/<project>/sessions/<id>/`.

3. Plan
   - `python3 scripts/devnest/info_find.py plan --query "<query>"`
     (or `node .devin/skills/info-find/info-find.mjs --query "<query>"`
     — identical output). `--quick` = local sources only;
     `--web` forces the web rung.
   - Intents: `ssot`, `code`, `service-health`, `mcp`, `web`,
     `general-doc`, `explore` (feature/option expansion), `ansible`
     (playbook/inventory discovery). Trade-specific web terms
     (stock/swap/dividend/…) only route inside the `trade` project.

4. Run local sources
   - `python3 scripts/devnest/info_find.py run --query "<query>"`
     executes every locally-runnable source the plan routed to and
     prints ranked, cited JSON. Sources: `ssot`, `code`, `health`,
     `mddb` (vector-search over doc collections), `mcp` (policy
     extraction from `**/ssot.mcp-tools.yml`), `fanout`
     (`scripts/search/fanout.py` — every declared index concurrently:
     MDDB live-discovery, repo, board, gdrive, hotmail-meta, pdf-index,
     bank-alerts, bank-txns, yomi LINE — supersedes the narrow `mddb`
     leg when it returns hits), and `ansible` (board-api
     `GET /ansible/catalog` — the structured playbook index; use it
     for "which playbook does X", never grep `ansible/playbooks/`
     first; execution stays on `scripts/ansible-run.sh`).
   - `--sources a,b,c` restricts; `--offline` marks remote sources
     unavailable instead of deferred.

4a. GitHub precedent rung (`explore` intent)
   - Internal sources first, then repo discovery via
     `web_search "<domain terms> github"`, then implementation-level
     via github MCP `search_code`/`search_issues`. Per project record
     name/what/why/fit/maturity; findings go onto the kanban card via
     board-api comment — precedent research is card work.

5. Agent-tool sources (marked `deferred` in `sources`)
   - `web` → `web_search`/`webfetch`; cache raw JSON in the session
     dir; summarize top 3–5 with URL citations.
   - `mcp` call → read the cited `policy.<domain>` section first
     (`info_find.py mcp-policy <domain>` prints it), then
     `mcp_list_tools` + `mcp_call_tool` on that server only — the
     policy domain is the allowlist boundary. Before any MCP call,
     `grep` the relevant `policy.<domain>` in `**/ssot.mcp-tools.yml`.
   - `github` → as in 4a.
   - If you lack the tool a deferred source needs, report it
     `unavailable` — never fake results.

6. MDDB health preflight
   - `python3 scripts/devnest/info_find.py mddb-health` (idc03,
     tailnet-only). If not 200, `ask_user_question`: fall back to
     SSOT/code grep, web search, or cancel. 429/503 = degraded.

7. Fail safe
   - A down/denied/erroring source is reported in `sources` with
     `status: unavailable|error` + `reason`; remaining sources still
     answer. Never block the whole query on one source; state any
     fallback you used.

8. Answer with citations
   - Results are pre-ranked (mddb > web > github > fanout/ansible >
     ssot/health > mcp > code), deduped by citation. Every claim
     carries `{path, lines}` / `{collection, id, path}` /
     `{endpoint, name}` / `{url}`. If nothing matches, say so and
     offer: rephrase, broaden, or `--web`.
   - Stale pointer/citation → record once:
     `python3 scripts/chaba/pointer-stale-add.py --pointer-ref <ref>
     --canonical-ref <ref>` (local Phase D telemetry, OPS-1368).

9. Audit
   - `python3 scripts/devnest/info_find.py record --session <id>
     --result '<short json>' --elapsed-ms <ms> --resolved yes|no`
     appends the outcome to the session's `audit.ndjson`. Pass your
     measured wall time (query → answer) and the resolved verdict —
     these feed capture-metrics.py time-to-find and
     verified-resolution metrics; without them the find is invisible
     to Phase D telemetry.

Safety for other sessions:

- All cache and audit files live under
  `~/.cache/devin/info-find/<project>/sessions/<session>/` — outside
  any git tree; the skill folder stays read-only.
- Nothing is written to the skill directory; the package stays
  reusable across agents and projects.
