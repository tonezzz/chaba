# Database-tier catalog (lab-database-catalog, 2026-12-19)

Schema-level index of Chaba's database estate — the layer below
`docs/ssot/generated/data-assets.yml` (path/API-level, OPS-1731).

- Generator: `scripts/data-asset-catalog-db.py` (live probes, read-only)
- Output: `docs/ssot/generated/data-assets-db.yml`
- Read surface: `GET /data-assets-db` on board-api
  (`?q=`, `?engine=`, `?host=`, `?status=`, `?canonical=`)

## Topology (verified live 2026-12-19)

| engine | location | role |
|---|---|---|
| mddb :11023 | idc03 | memory/primary leader — ada-ha-bank-*, devin-lesson-bank (35 collections, ~256k docs) |
| mddb :11027 | idc03 | content/CMS leader — ada-cms-*, chaba-*, kb-*, infrastructure-ssot, chaba-lessons, job-runs (22 collections, ~567k docs) |
| mddb :11025 | idc02 | ops/telemetry leader — ada-ha-events/actions/snapshots/recall-summary, scenario-reports, yomi-digest (25 collections) |
| mddb :11026 | idc03 | logs leader — host-logs (~790k docs, high-churn), device-telemetry, ops-digests |
| mddb :11028 | idc02 | embed replica — RETIRED 2026-12-20 (card mddb-embed-11028-retire-execution); cold copy `~/backups/mddb-embed-11028-retired-20261220/` to ~2026-12-27 |
| mddb :11123 | idc01 | DR follower of :11023 — UNREACHABLE (host down) |
| postgres | tony-dell `chaba-postgres-16` quadlet | pgvector pg16; db `chaba` shared app store (market_bars, health_checks, yomi messages/conversations, forecast_*, gpu_queue_jobs), db `trade` empty, db `postgres` system |
| sqlite | idc03 `~/.local/share/yomi/search-index.db` | yomi LINE index — canonical; tony-dell copy is stale leftover |
| sqlite | `~/.config/*/home-assistant_v2.db` | HA recorder DBs — tony-dell devnest-ha/kk-ha/mn-ha-dev, idc03 home-assistant/kk-ha |
| sqlite | tony-dell `~/.config/authelia/db.sqlite3` | Authelia IdP |
| sqlite | tony-dell `~/bank-harvest/pdf-index.db` | bank statement PDF index |
| jsonl/csv | see per-store entries | bank-harvest, gold-eval, news-candidates, fdi/gold experiment panels |

## Canonical resolutions (the "which copy is truth" answers)

- **bank-harvest** `~/bank-harvest` — canonical = **tony-dell** (jobs
  host=tony_dell, fresh daily). tony-macbook copy = stale replica
  (last write 2026-12-13).
- **yomi search-index.db** — canonical = **idc03** (yomi-api +
  yomi-update-* jobs run there). tony-dell `~/.local/share/yomi/` copy
  is a stale leftover (2026-10-13).
- **gold-eval** `~/gold-eval` — canonical = **tony-dell** (all
  gold-*/set-paper jobs host=tony_dell). tony-macbook holds only a
  partial `paper/` legacy (2026-12-12).
- **news_candidates.jsonl + seen-state** — canonical = **idc03 served
  checkout** `chaba-tony-dell/experiments/fdi-sector-impact/data/`
  (gitignored, board-api `/news-candidates` appends there).
  `$DATA_DIR/fdi-sector-impact/` = read-only nightly mirror.
- **fdi event catalog** (`catalog/*.jsonl`) — canonical = idc03 served
  checkout; `$DATA_DIR` mirror.
- **fdi set_stocks panels** (87 CSVs) — canonical = idc03 served
  checkout; `$DATA_DIR` mirror.
- **fdi set_margin_*.csv** — canonical = **tony-dell exec checkout**
  `~/CascadeProjects/chaba/experiments/fdi-sector-impact/data/`
  (writer `thai-assets-lab` host=tony_dell). NOT on idc03, NOT in the
  data tier — single-copy store.
- **gold set*_stocks*/price panels** — canonical = tony-dell exec
  checkout `experiments/gold-thb-usd-causality/data/`; `$DATA_DIR`
  mirror (set50_factsheets ~1.1G doc-store NOT in tier).
- **postgres** — single canonical instance (tony-dell quadlet).
- **mddb :11028** — RETIRED 2026-12-20 (was read replica of :11027 subset, never canonical).

## Known gaps / honest-unreachable (2026-12-19)

- `event_news_links.jsonl` (card spec) — **not found** on idc03
  served/exec, tony-dell exec, or $DATA_DIR. Nearest live artifacts:
  fdi `catalog/news_events_*.jsonl`, `news_candidates.jsonl`.
- open-notebook/surreal on idc01 — **retired** (card
  open-notebook-retention, archived); host itself unreachable.
- weaviate :8084 — unit `.parked`; vector search degraded to MDDB
  embeddings.
- postgres MCP `pg_connect` — **FIXED 2026-12-30** (card
  lab-data-assets-db-ops): `postgres-mcp-{ro,}.env` DATABASE_URL used
  host `tony-dell`, which resolves to 127.0.1.1 in tony-dell's own
  /etc/hosts while the quadlet binds only 127.0.0.1/100.68.142.13.
  Repointed: tony-dell envs → `127.0.0.1`, tony-omen/tony-macbook envs
  → tailnet IP `100.68.142.13` (name already resolved correctly there,
  IP removes the DNS dependency). idc03/idc02 reach postgres via the
  ssh-relay allowlists that exec the wrapper on tony-dell — fixed by
  the same tony-dell env edit. Verified pg_connection_status
  connected=true via the real run-postgres-mcp.sh MCP handshake.
- mddb `/v1/stats` exposes no per-collection last_write — collection
  rows carry `last_write: null`; plane-level `stats_computed_at` is
  recorded instead.

## Regeneration

`python3 scripts/data-asset-catalog-db.py` — probes MDDB planes over
HTTP, postgres via `podman exec … psql`, sqlite/jsonl locally and via
one ssh python3 call per remote host. `--no-probe` for offline shape.
Weekly regen wired 2026-12-30 (card lab-data-assets-db-ops): job
`data-assets-db-regen` on tony_dell, Tue 06:20 +07 — ExecStart[0]
regenerates, ExecStart[1] `scripts/data-assets-db-commit.sh`
pathspec-commits + git-safe-push (exec-checkout precedent; kanban-commit
does not sweep this path). Runbook:
`docs/ssot/jobs/lab/2026-12-30-data-assets-db-regen.yml`.
