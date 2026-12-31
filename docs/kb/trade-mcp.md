# trade-mcp — trading system read door (OPS-3711)

One MCP door into the Chaba trading estate for agent lanes. Replaces the
"grep registry + parse journal + read reports" scavenger hunt with typed
tools. Card: `trade-mcp-server` (OPS-3711).

## What it is

`mcp-servers/mcp-trade/server.py` — FastMCP stdio server, stdlib +
`mcp` package only, **no network, no secrets**. Reads local files on the
host it runs on (tony-dell is the data home).

## Tools

| Tool | Returns |
|---|---|
| `trading_status` | registry counts by status, last run+result per trading job (job-runs.jsonl), vi-paper-ledger nav/date, daily-loop last brief/track/reconcile, paper-summary counts |
| `trading_strategies` | query `strategy-registry.json` — filters: status, asset_class, horizon, query substring; `strategy_id` returns the full record |
| `trading_journal` | tail `~/set-eval/shadow-alerts/journal.jsonl` — filters: strategy_id, kind (plan/entry/exit/track/reconcile/shadow-position), limit |
| `trading_marks` | latest shadow-position mark per strategy@variant + last reconcile mark counts (marked/stale, deviations) |
| `trading_score` | newest `docs/reports/vi-scoreboard-*.json` top-N variants + vi-paper-ledger NAV vs bench |
| `trading_paper` | paper-book NAV vs benchmark — `track=vi|set|gold|all`; set/gold pick newest summary per book family (oos preferred) |
| `trading_report` | fetch `docs/reports/<basename>.{json,md}` — basename only, traversal-proof |
| `trading_run` | start an allowlisted trading systemd unit — **gated**: `confirm=true` required, oneshot units only, never direct script exec |

## Roots (env)

| Env | Default | Holds |
|---|---|---|
| `CHABA_REPO` | `~/CascadeProjects/chaba` | registry, docs/reports |
| `SET_EVAL_DIR` | `~/set-eval` | shadow-alerts journal, paper summaries |
| `GOLD_EVAL_DIR` | `~/gold-eval` | gold paper summaries |
| `JOB_RUNS` | `~/var/chaba/reports/job-runs.jsonl` | per-job run envelopes |

State dirs are host-local — off tony-dell the read tools return
`{"ok": false, "error": "missing: ..."}`. Override the env vars to point
at a mounted checkout.

## Registration

- SSOT: `docs/ssot/infrastructure/ssot.mcp.yml` → `servers.trade`
  (status: declared, devin config_files, windsurf: false)
- Allowlist: `ansible/files/mcp-scripts/allowlist.trade.json` — deployed
  to `~/.config/devin/mcp-scripts/` by `deploy-mcp-scripts.yml`
- Lane config: `scripts/generate-mcp-config.py --profile home` emits the
  `trade` entry into `~/.config/devin/mcp_config.json` (mcp-allowlist
  wrapper form)

## trading_run allowlist

`trading-daily-brief`, `trading-daily-track-midday`,
`trading-daily-track-close`, `trading-daily-reconcile`,
`trading-shadow-alerts`, `vi-paper-refresh`, `vi-scoreboard-weekly`,
`vi-score-incremental-weekly`, `vi-us-paper-refresh`,
`vi-paper-monitor`, `gold-thb-usd-lab`, `gold-paper-trade`,
`set-pump-watch`, `set-anomaly-scan`, `set-dist-climax-scan`.

The tool refuses without `confirm=true`, refuses units outside the
allowlist, and verifies the unit exists in `systemctl --user` before
starting. Job runs still emit their normal job-runs.jsonl envelopes via
the units' own ExecStopPost — the MCP adds no side channel.

## Verify

```bash
python3 -c "
import sys; sys.path.insert(0,'mcp-servers/mcp-trade')
import server
print(server.trading_status()['registry'])
print(server.trading_paper(track='vi'))
"
```

Expected on tony-dell: registry `total: 43`, vi nav ~998497 (2026-12-13).
