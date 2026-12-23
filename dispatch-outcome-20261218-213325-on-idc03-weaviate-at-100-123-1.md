# Dispatch outcome — trading-verdicts-weaviate (2026-12-18)

## What was built

`TradingVerdict` Weaviate collection on idc02 (`http://100.123.163.11:8084`) —
a semantic evidence base over every trading strategy verdict (graveyard +
positive exemplars), using the same hybrid pattern as `SSOTDocument`:
vectorizer none, cosine HNSW, client-supplied 384-dim all-MiniLM-L6-v2
vectors from the embedding service at `:5000`, BM25 inverted index.

## Deliverables

- `scripts/board/trading-verdicts-index.py` (~900 lines) — builds one
  `VerdictRecord` per strategy slug, merges evidence from
  `docs/reports/edge-exhaust/*.md`, `docs/reports/vi-eval-*.{md,json}`,
  `experiments/trading-strategy-eval/strategy-registry.json`,
  trading-tagged card comms (TERM_SLUG attribution + per-slug verdict
  windowing), and 17 `~/set-eval/paper` summary JSONs scp'd into the
  tracked `docs/reports/trading-verdicts-src/set-eval-paper/` dir.
  Commands: `ingest` (idempotent upsert by slug-hash object id),
  `search`, `health`, `serve` (POST `/trading-search`, GET `/health`).
- `mcp-servers/mcp-weaviate/server.py` — new `search_trading_verdicts`
  MCP tool (hybrid query, optional `verdict_class` filter,
  `TRADING_WEAVIATE_URL`/`TRADING_EMBEDDING_URL` env overrides).
  Canonical copy only; the stale `mcp/mcp-weaviate/` mirror untouched.
- `docs/ssot/jobs/trading/2026-12-18-trading-verdicts-weaviate.yml` — runbook.
- `docs/reports/trading-verdicts-src/set-eval-paper/*.json` — 17 source
  ledgers (committed so re-ingest is reproducible off-host).

## Result

- Ingest: **159 objects upserted, 0 failed** (47 strategy slugs + ~82
  `card/*` fallback records + vi-eval rows merged by slug).
- Verify query 1 `momentum small cap`: liquidity-gated-momentum (dead,
  retire|RETIRE/DEAD|DEMOTE) top hit; **stock-mom6 dead RETIRE** and
  **mai-dual-momentum needs-more-OOS/DEMOTE** both surface (registry
  status incubate-paper → class alive, verdict field carries the
  demote labels).
- Verify query 2 `quality scoring`: vi-eval pillar findings surface —
  skill-vi-v1-no-quality / vi-v1-no-quality eval-positive,
  quality-profitability eval-marginal/eval-negative, vi-quality-value
  incubate, vi-cohort-decay pillar-decay note.
- `/trading-search` endpoint verified live (hybrid mode, health ok).

## How to verify

```
python3 scripts/board/trading-verdicts-index.py health
python3 scripts/board/trading-verdicts-index.py search 'momentum small cap' --limit 8
python3 scripts/board/trading-verdicts-index.py search 'quality scoring' --limit 8
python3 scripts/board/trading-verdicts-index.py serve --port 3012   # POST /trading-search
# or via MCP: search_trading_verdicts(query='momentum small cap')
```

Commit `05c6b3e05f5` on `dispatch/20261218-213325-on-idc03-weaviate-at-100-123-1`
(not pushed, per dispatch rules). Card comms posted.

## Follow-ups (not done here)

- `/trading-search` serve mode is on-demand only — promote to a
  declared ssot.jobs.yml unit if always-on is wanted.
- MCP tool activates wherever mcp-weaviate is deployed; env defaults
  point at tailnet IPs so no config change needed.
- Re-run `ingest` after new edge-exhaust/vi-eval/registry sources land.

lessons:
- `data/` is gitignored — scp'd source JSONs for an indexer belong under `docs/reports/<slug>-src/` (tracked) so re-ingest works on other hosts.
- Weaviate GraphQL `hybrid` takes the query vector inline in the `vector` arg (client-computed); `_additional { score }` is the relevance field.
- Card-comms verdict attribution needs per-slug verdict windowing — trading cards discuss many strategies and cross-attribution pollutes verdict fields.
- `pkill -f '<script> serve'` from the same shell can return odd exit codes; verify with pgrep + a port probe instead.
