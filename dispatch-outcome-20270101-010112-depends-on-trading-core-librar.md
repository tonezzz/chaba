# Dispatch outcome — trade-mcp-server (OPS-3711)

Date: 2027-01-01 · Host: tony-omen · Branch: dispatch/20270101-010112-depends-on-trading-core-librar

## Result: no-op — work already merged and verified upstream

The card's spec was fully delivered on 2026-12-31 by an earlier session
(card comms 20:08: "DONE inline (OPS-3711): PRs #630 + #633 merged").
This run re-verified the deliverable end-to-end instead of rebuilding it.
Prior dispatch attempts failed because the claude executor crashed in
seconds while the work was already in master — a verification pass is the
correct close-out, not a re-implementation.

## What exists (all in origin/master, confirmed in this worktree)

- `mcp-servers/mcp-trade/server.py` (557 lines) — FastMCP stdio server,
  squash-merged as `1d7b43f1038` (PR #630).
- `5347069d9c8` (PR #633) — added `ansible/files/mcp-scripts/allowlist.trade.json`
  to the tony-dell deploy-mcp-scripts matrix.
- `docs/ssot/infrastructure/ssot.mcp.yml` → `servers.trade`
  (status: operational, devin config_files, windsurf: false, env roots).
- `ansible/files/mcp-scripts/allowlist.trade.json` — wrapper allowlist for
  the 8 tools.
- `docs/kb/trade-mcp.md` — runbook (tools table, env roots, allowlist,
  registration steps).

## Live verification (this run, on tony-dell via ssh, read-only)

- `trade` present in `~/.config/devin/mcp_config.json` server list
  (20 entries incl. trade).
- `trading_run("vi-paper-refresh", confirm=False)` → refused
  ("re-call with confirm=true after user approval").
- `trading_run("rm-rf-everything", confirm=True)` → refused
  (not in allowlist).
- `trading_status` → ok, registry 43 strategies
  (by_status: candidate 16, incubate-paper 10, dead 9, reject 6, retire 2),
  39 trading jobs from job-runs.jsonl, vi-paper-ledger nav_post
  998497.77 THB dated 2026-12-13.
- `trading_strategies(status="incubate-paper")` → ok, filtered results.
- `trading_journal(limit=2)` → ok, 308 records matched.
- `trading_marks` → ok, 2 latest marks, last reconcile as_of 2026-12-31.
- `trading_score(top_n=3)` → ok, vi-scoreboard-2026-12-27.json rows +
  vi_paper nav.
- `trading_paper(track="all")` → ok, vi/set/gold book keys.
- `trading_report("vi-paper-replay-neutral-2026-12-13")` → ok, JSON report.
- `python3 -m py_compile` clean; `mcp.server.fastmcp` importable on both
  tony-omen and tony-dell.

## spec_coverage

```yaml
spec_coverage:
  - item: "trading_status — registry counts by status, last-run/freshness per trading job, ledger freshness"
    status: done
    note: "verified live on tony-dell: 43 strategies by_status, 39 job-runs, vi-paper-ledger nav/date"
  - item: "trading_strategies — query registry by status/asset_class/horizon; one strategy detail incl. exact_rules summary"
    status: done
    note: "filters status/asset_class/horizon/query + strategy_id full record; verified live (status=incubate-paper)"
  - item: "trading_journal — open positions + recent transitions from journal.jsonl (kind=plan/entry/exit/reconcile)"
    status: done
    note: "tails journal.jsonl with strategy_id/kind filters; 308 records matched live"
  - item: "trading_marks — latest marks + unmarked positions"
    status: done
    note: "latest shadow-position mark per strategy@variant + last reconcile counts; verified live"
  - item: "trading_score — vi-score rows / scoreboard snapshot (top-N, gates, kill-criteria status for vi-paper)"
    status: done
    note: "newest vi-scoreboard-*.json top-N + vi-paper-ledger NAV vs bench; verified live"
  - item: "trading_paper — paper-book NAV vs benchmark per track (vi-paper-ledger.json, set-*-paper ledgers, gold-paper)"
    status: done
    note: "track=vi|set|gold|all; set/gold pick newest summary per book family; verified live"
  - item: "trading_report — fetch a dated report/scoreboard/verdict artifact by id"
    status: done
    note: "basename-only traversal-proof fetch of docs/reports/<id>.{json,md}; verified live"
  - item: "trading_run <job> — trigger a collector/refresh on demand (explicit confirm; never auto)"
    status: done
    note: "15-unit allowlist + confirm=true + systemctl --user existence check; refusal verified live both ways"
  - item: "READ-ONLY by default — no card/job/report mutations"
    status: done
    note: "all tools are file reads; only trading_run shells out and only to systemctl --user start on allowlisted oneshots"
  - item: "trading_run goes through the same systemd/job path jobs use, never direct script exec"
    status: done
    note: "subprocess systemctl --user start <unit>.service; unit must exist in list-unit-files"
  - item: "secrets stay in ~/.config/secrets/ env files"
    status: done
    note: "server is stdlib+mcp only, no network, no secrets; env roots are plain paths"
  - item: "register per mcp-servers conventions + ssot docs"
    status: done
    note: "ssot.mcp.yml servers.trade status:operational + allowlist.trade.json in deploy matrix + docs/kb/trade-mcp.md"
  - item: "Done condition: server listed in mcp_config.json"
    status: done
    note: "verified 'trade' in tony-dell ~/.config/devin/mcp_config.json (state dirs are host-local to tony-dell by design)"
  - item: "Done condition: all read tools return live data verified against the underlying files"
    status: done
    note: "all 7 read tools exercised live on tony-dell against real registry/journal/marks/scoreboard/ledgers/reports"
  - item: "Done condition: trading_run refuses without confirm"
    status: done
    note: "verified: confirm=false refused; non-allowlisted unit refused even with confirm=true"
  - item: "Done condition: documented in docs/kb/ or ssot MCP registry"
    status: done
    note: "docs/kb/trade-mcp.md runbook + ssot.mcp.yml servers.trade entry"
```

## Notes / non-gaps

- `trade` is registered on tony-dell only — intentional: `~/set-eval`,
  `~/gold-eval`, and `job-runs.jsonl` are host-local to tony-dell. Off-host
  tools degrade to `{"ok": false, "error": "missing: ..."}` rather than
  crashing; env roots (CHABA_REPO/SET_EVAL_DIR/GOLD_EVAL_DIR/JOB_RUNS) can
  be overridden. Adding it to other hosts' mcp_config.json would list
  tools that mostly error — not done, by design.
- No commits produced by this run — verification only.

lessons:
  - "Cards whose work is 'DONE inline' in comms but whose dispatch action stays queued will be re-dispatched and burn failed attempts — the correct close-out is a verification pass + 'no-op:' comms, not re-implementation."
  - "trade-mcp tools are directly callable as plain python functions (FastMCP @mcp.tool() returns the fn) — sys.path.insert the server dir and call trading_status() etc. for live smoke tests over ssh, no MCP handshake needed."
  - "mcp_config.json lives per-host; 'server listed in mcp_config.json' must be verified on the host that owns the state dirs (tony-dell for trade), not the dispatch host."
